import { useEffect, useRef, useState } from "react";
import { UnauthorizedError, downloadQualityReport, getQualityReport } from "../../api";
import { useLoad } from "../../hooks/useLoad";
import { downloadZip } from "../../services/journalExport";
import { ASKS, MEASURES, measuresOf, scoreText, whenText, type QualityReport, type QualityRun } from "../../services/quality";
import { SafeMarkdown } from "../SafeMarkdown";
import { MeasureTiles } from "./Scores";

export function DownloadReport({ run, onLogout, before }: { run: QualityRun; onLogout: () => void; before?: () => Promise<boolean> }) {
  const [state, setState] = useState<"ready" | "making" | "failed">("ready");

  const download = async () => {
    if (before && !(await before())) return;
    setState("making");

    try {
      downloadZip(`infomate-quality-${run.id}.pdf`, await downloadQualityReport(run.id));
      setState("ready");
    } catch (failure) {
      if (failure instanceof UnauthorizedError) onLogout();
      else setState("failed");
    }
  };

  return (
    <>
      <button type="button" className="study-button study-button--main" disabled={state === "making"} aria-busy={state === "making"} onClick={() => void download()}>
        {state === "making" ? "Making the PDF…" : "Download PDF"}
      </button>
      {state === "failed" && <p className="error-message" role="alert">The PDF could not be made. Please try again.</p>}
    </>
  );
}

const List = ({ id, title, items }: { id: string; title: string; items: string[] }) => (
  <section className="system-card" aria-labelledby={id}>
    <h2 id={id}>{title}</h2>
    <ul className="quality-points">{items.map((item) => <li key={item}>{item}</li>)}</ul>
  </section>
);

function Kinds({ report }: { report: QualityReport }) {
  const measures = measuresOf(report);

  return (
    <section className="system-card" aria-labelledby="report-kinds">
      <h2 id="report-kinds">Scores by kind of question</h2>
      <div className="system-scroll quality-overview" tabIndex={0} role="group" aria-label="Scores by kind of question">
        <table>
          <thead><tr><th scope="col">Kind</th><th scope="col">Questions</th>{measures.map(({ key, name }) => <th key={key} scope="col">{name}</th>)}</tr></thead>
          <tbody>
            {report.kinds.map(({ kind, questions, means }) => (
              <tr key={kind}>
                <th scope="row">{kind}</th>
                <td data-label="Questions">{questions}</td>
                {measures.map(({ key, name }) => <td key={key} data-label={name}>{scoreText(means[key])}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Overview({ report }: { report: QualityReport }) {
  const measures = measuresOf(report);

  return (
    <section className="system-card" aria-labelledby="report-overview">
      <h2 id="report-overview">Scores of each question</h2>
      <div className="system-scroll quality-overview" tabIndex={0} role="group" aria-label="Scores of each question">
        <table>
          <thead><tr><th scope="col">Question</th>{measures.map(({ key, name }) => <th key={key} scope="col">{name}</th>)}</tr></thead>
          <tbody>
            {report.questions.map((one, index) => (
              <tr key={one.id}>
                <th scope="row"><a href={"#report-" + one.id} onClick={(event) => {
                  event.preventDefault(); // the address belongs to the pages
                  const heading = document.getElementById("report-" + one.id);
                  heading?.scrollIntoView?.({ block: "start" });
                  heading?.focus({ preventScroll: true });
                }}>{index + 1}. {one.question}</a></th>
                {measures.map(({ key, name }) => (
                  <td key={key} data-label={name} className={one.weak.includes(key) ? "is-weak" : undefined}>
                    {scoreText(one.scores[key])}{one.weak.includes(key) && <small>Weak</small>}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="system-quiet">Weak: below 0.5, or above 0.5 for noise, where lower is better.</p>
    </section>
  );
}

function Questions({ report }: { report: QualityReport }) {
  return (
    <section className="system-card" aria-labelledby="report-questions">
      <h2 id="report-questions">Questions and answers</h2>
      {report.questions.map((one, index) => (
        <article key={one.id} className="quality-answer">
          <h3 id={"report-" + one.id} tabIndex={-1}>{index + 1}. {one.question}</h3>
          {one.kind && <p className="system-quiet">{one.kind}</p>}
          <div className="quality-pair">
            <div><h4>InfoMate's answer</h4><SafeMarkdown text={one.answer} /></div>
            <div><h4>The right answer</h4><p className="quality-text">{one.reference}</p></div>
          </div>
          {report.judge && (
            <ul className="quality-lines">
              {MEASURES.filter(({ key }) => one.scores[key] !== null).map(({ key, name, lowerIsBetter }) => (
                <li key={key}>
                  <strong>{name}</strong>
                  <span>{scoreText(one.scores[key])}</span>
                  <small>{lowerIsBetter ? "Lower is better" : "Higher is better"}{one.weak.includes(key) && ". Weak"}</small>
                </li>
              ))}
            </ul>
          )}
          <h4>Judged by hand</h4>
          <p className="system-quiet">{one.review ? ASKS.map(({ key, text }) => `${text} ${one.review![key]}`).join(" · ") : "Not judged yet."}</p>
          <details>
            <summary>Passages the search found ({one.contexts.length})</summary>
            <p className="system-quiet">Best first. [C1] in the answer is the first one.</p>
            <ol className="quality-passages">
              {one.contexts.map(({ document, text }, at) => <li key={at}><small>{at + 1}. {document}</small><p className="quality-text">{text}</p></li>)}
            </ol>
          </details>
        </article>
      ))}
    </section>
  );
}

// The whole run for a reader who did not run it, with the scores of every answer. The PDF has the same parts, and
// every sentence comes from the server, so the two always say the same.
export function ReportView({ run, before, onClose, onLogout }: { run: QualityRun; before: QualityRun | undefined; onClose: () => void; onLogout: () => void }) {
  const load = useLoad(run.id, () => getQualityReport(run.id), onLogout);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    heading.current?.focus();
  }, []);

  return (
    <>
      <section className="system-card" aria-labelledby="report-title">
        <h2 id="report-title" ref={heading} tabIndex={-1}>Answer quality report</h2>
        <p className="system-quiet">
          Test of {whenText(run.started)}{run.note && `: ${run.note}`}. {run.judge ? `Judged by ${run.judge}.` : "Collected without the AI judge."}
        </p>
        {load.status === "ready" && <ul className="quality-points">{load.data.findings.map((one) => <li key={one}>{one}</li>)}</ul>}
        <div className="quality-row is-start">
          <DownloadReport run={run} onLogout={onLogout} />
          <button type="button" className="study-button" onClick={onClose}>Close the report</button>
        </div>
      </section>
      {load.status === "loading" && <p className="system-quiet" role="status">Loading the report…</p>}
      {load.status === "error" && <p className="error-message" role="alert">The report could not be loaded. Close it and try again.</p>}
      {load.status === "ready" && (
        <>
          {run.judge && <section aria-labelledby="report-scores"><h2 id="report-scores">Average scores</h2><MeasureTiles run={load.data} before={before} /></section>}
          {run.judge && load.data.kinds.length > 0 && <Kinds report={load.data} />}
          {run.judge && <Overview report={load.data} />}
          <Questions report={load.data} />
          <List id="report-method" title="How it was tested" items={load.data.method} />
          <List id="report-limits" title="What to keep in mind" items={load.data.limits} />
        </>
      )}
    </>
  );
}
