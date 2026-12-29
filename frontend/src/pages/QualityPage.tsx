import { useState } from "react";
import { getQualityRun, getQualityRuns } from "../api";
import { PageHead } from "../components/PageHead";
import { WorkspaceShell } from "../components/WorkspaceShell";
import { Evidence, JudgePanel } from "../components/quality/JudgePanel";
import { AllRuns } from "../components/quality/AllRuns";
import { DownloadReport, ReportView } from "../components/quality/ReportView";
import { AnswerScores, MeasureTiles, PersonAndAi } from "../components/quality/Scores";
import { useLoad } from "../hooks/useLoad";
import { ask } from "../services/confirm";
import { ASKS, comparable, inOrder, whenText, type QualityRun, type QualityRunDetail } from "../services/quality";

function Questions({ run, onJudge }: { run: QualityRunDetail; onJudge: (id: string) => void }) {
  return (
    <>
      <h2>Questions</h2>
      <p className="system-quiet">The weakest answers you have judged come first.</p>
      <div className="quality-questions">
        {inOrder(run.questions).map((one) => (
          <details key={one.id}>
            <summary>{one.question}<small>{one.review ? `You said it is correct: ${one.review.correct}` : "Not judged yet"}</small></summary>
            <Evidence item={one} />
            {one.review ? (
              <>
                <h4>Your answers</h4>
                <p className="system-quiet">{ASKS.map(({ key, text }) => `${text} ${one.review![key]}`).join(" · ")}</p>
                {one.scores && <><h4>What the AI judge said</h4><AnswerScores scores={one.scores} review={one.review} /></>}
              </>
            ) : run.judge && <p className="system-quiet">The AI scores are hidden until you judge it.</p>}
            <div><button type="button" className="study-button" onClick={() => onJudge(one.id)}>{one.review ? "Judge again" : "Judge this answer"}</button></div>
          </details>
        ))}
      </div>
    </>
  );
}

type Tab = "scores" | "questions" | "judge" | "runs";

function Tabs({ run, tab, onPick }: { run: QualityRun; tab: Tab; onPick: (tab: Tab) => void }) {
  const left = run.done - run.reviewed;
  const tabs: { id: Tab; label: string }[] = [
    { id: "scores", label: "Scores" },
    { id: "questions", label: "Questions" },
    { id: "judge", label: "Judge" + (left > 0 ? ` (${left})` : "") },
    { id: "runs", label: "All runs" },
  ];

  return (
    <div className="study-tabs" role="tablist" aria-label="Parts of this run">
      {tabs.map(({ id, label }, at) => (
        <button
          key={id} type="button" role="tab" id={"quality-tab-" + id} aria-selected={tab === id} aria-controls="quality-panel"
          tabIndex={tab === id ? 0 : -1} onClick={() => onPick(id)}
          onKeyDown={(event) => {
            const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
            if (!step) return;
            event.preventDefault();
            const next = tabs[(at + step + tabs.length) % tabs.length].id;
            onPick(next);
            document.getElementById("quality-tab-" + next)?.focus();
          }}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

// How good the answers about documents are: the AI judge's scores and a person's own, for an administrator. Every
// question and document is invented; nothing a user wrote is on this page.
export function QualityPage({ onLogout, displayName = "" }: { onLogout: () => void; displayName?: string }) {
  const [version, setVersion] = useState(0);
  const [picked, setPicked] = useState<string | null>(null);
  const [judging, setJudging] = useState<{ startAt: string | null } | null>(null);
  const [reportOf, setReportOf] = useState<string | null>(null);
  const list = useLoad("runs", getQualityRuns, onLogout, version);
  const runs = list.status === "ready" ? list.data : [];
  const [tab, setTab] = useState<Tab>("scores");
  const at = Math.max(runs.findIndex(({ id }) => id === picked), 0);
  const run = runs[at];
  // Stays on this run while judging, also when a newer one is written meanwhile
  const judge = (startAt: string | null) => {
    setPicked(run.id);
    setJudging({ startAt });
  };
  const pick = (id: string) => {
    setPicked(id);
    setTab("scores");
    document.getElementById("quality-tab-scores")?.focus(); // the button that was pressed is gone
  };
  const before = runs[at + 1];
  // The report shows what the AI said about every answer, which would influence a person who still has to judge
  const mayShowAll = async () => !run.judge || run.reviewed >= run.done || ask({
    title: "Show every AI score?",
    text: `You have judged ${run.reviewed} of ${run.done} answers by hand. The report shows the AI's scores for all of them, which can influence your own judgement.`,
    action: "Show the scores",
  });
  const openReport = async () => {
    if (!(await mayShowAll())) return;
    setPicked(run.id); // stays on this run, also when a newer one is written meanwhile
    setReportOf(run.id);
  };
  const reporting = run !== undefined && reportOf === run.id;
  const detail = useLoad(run?.id ?? null, () => getQualityRun(run.id), onLogout, version);
  const questions = detail.status === "ready" ? detail.data : null;

  return (
    <WorkspaceShell current="quality" title="Quality" displayName={displayName} onLogout={onLogout}>
      <main className="library-page system-page quality-page">
        <div className="system-inner">
          <PageHead title="Quality" text="How good the answers about documents are. Tested with invented questions: no one's chats are used." />

          {list.status === "loading" && <p className="system-quiet" role="status">Loading the runs…</p>}
          {list.status === "error" && (
            <div className="quality-row">
              <p className="error-message" role="alert">The runs could not be loaded.</p>
              <button type="button" className="study-button" onClick={() => setVersion((now) => now + 1)}>Try again</button>
            </div>
          )}
          {list.status === "ready" && !run && (
            <section className="system-card">
              <h2>No runs yet</h2>
              <p className="system-quiet">Start the app, then run this in backend/evals. The answers appear here.</p>
              <code className="quality-command">.venv\Scripts\python evaluate_rag.py</code>
            </section>
          )}

          {run && judging && questions && (
            <JudgePanel
              run={questions} startAt={judging.startAt} onLogout={onLogout}
              onSaved={() => setVersion((now) => now + 1)} onClose={() => setJudging(null)}
            />
          )}

          {run && !judging && reporting && <ReportView run={run} before={before} onLogout={onLogout} onClose={() => setReportOf(null)} />}

          {run && !judging && !reporting && (
            <section className="system-card quality-main" aria-label="This run">
              <div className="quality-row">
                <p className="system-quiet">
                  Run of {whenText(run.started)}{run.note && `: ${run.note}`}.{" "}
                  {run.judge ? `Judged by ${run.judge}.` : "Collected without the AI judge, so only your own judgement is shown."}
                  {!run.finished && (run.done < run.total ? ` Not finished: ${run.done} of ${run.total} questions answered.` : " Not finished: some answers have no scores yet.")}
                </p>
                <button type="button" className="study-button" onClick={() => void openReport()}>Open the report</button>
                <DownloadReport run={run} onLogout={onLogout} before={mayShowAll} />
              </div>

              <Tabs run={run} tab={tab} onPick={setTab} />

              <div className="quality-panel" id="quality-panel" role="tabpanel" aria-labelledby={"quality-tab-" + tab}>
                {tab === "scores" && (
                  <>
                    {run.judge && !run.hidden && <MeasureTiles run={run} before={before} />}
                    {run.judge && run.hidden && <p className="system-quiet">With so few answers, the averages would give the scores away: they are hidden until you have judged all of them.</p>}
                    {run.judge && before && !comparable(run, before) && <p className="system-quiet">Not compared with the run before: the judge or the test set is different, or one of them did not finish.</p>}
                    {!run.judge && <p className="system-quiet">This run has no AI scores. Judge its answers yourself under Judge.</p>}
                  </>
                )}

                {(tab === "questions" || tab === "judge") && detail.status === "loading" && <p className="system-quiet" role="status">Loading the answers…</p>}
                {(tab === "questions" || tab === "judge") && detail.status === "error" && <p className="error-message" role="alert">The answers of this run could not be loaded.</p>}
                {tab === "questions" && questions && <Questions run={questions} onJudge={judge} />}

                {tab === "judge" && (
                  <>
                    <h2>You and the AI judge</h2>
                    <div className="quality-row">
                      <p className="system-quiet">
                        You have judged {run.reviewed} of {run.done} answers.{run.judge && " Judging some by hand shows whether the AI judge can be trusted."}
                      </p>
                      {run.reviewed < run.done && (
                        <button type="button" className="study-button study-button--main" disabled={!questions} onClick={() => judge(null)}>Judge by hand</button>
                      )}
                    </div>
                    <PersonAndAi run={run} />
                  </>
                )}

                {tab === "runs" && <AllRuns runs={runs} shown={run.id} onPick={pick} />}
              </div>
            </section>
          )}
        </div>
      </main>
    </WorkspaceShell>
  );
}
