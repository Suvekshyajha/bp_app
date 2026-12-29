import { Fragment, useState } from "react";
import { measuresOf, scoreText, whenText, type MeasureKey, type QualityRun } from "../../services/quality";

// These stand in the table; the others of a run are one press away, so the table fits a laptop
const MAIN: MeasureKey[] = ["faithfulness", "answer_relevancy", "answer_accuracy", "context_precision", "context_recall"];

export function AllRuns({ runs, shown, onPick }: { runs: QualityRun[]; shown: string; onPick: (id: string) => void }) {
  const [opened, setOpened] = useState<string | null>(null);
  const measures = measuresOf(...runs);
  const main = measures.filter(({ key }) => MAIN.includes(key));
  const others = measures.filter(({ key }) => !MAIN.includes(key));
  const score = (run: QualityRun, key: MeasureKey) => (run.hidden ? "Hidden" : scoreText(run.means[key].mean));

  return (
    <>
      <h2>All runs</h2>
      <p className="system-quiet">Choose a run to see its scores and answers.</p>
      <div className="system-scroll quality-all" tabIndex={0} role="group" aria-label="All runs">
        <table>
          <thead>
            <tr>
              <th scope="col">Run</th>
              {main.map(({ key, name }) => <th key={key} scope="col">{name}</th>)}
              {others.length > 0 && <th scope="col">Other scores</th>}
            </tr>
          </thead>
          <tbody>
            {runs.map((run) => (
              <Fragment key={run.id}>
                <tr>
                  <th scope="row">
                    <button type="button" className="quality-pick" aria-pressed={run.id === shown} onClick={() => onPick(run.id)}>{whenText(run.started)}</button>
                    <small>{run.judge ? `Judged by ${run.judge}` : "No AI judge"}</small>
                    {run.note && <small>{run.note}</small>}
                  </th>
                  {main.map(({ key, name }) => <td key={key} data-label={name}>{score(run, key)}</td>)}
                  {others.length > 0 && (
                    <td data-label="Other scores">
                      <button
                        type="button" className="quality-pick" aria-expanded={opened === run.id} aria-label={`${opened === run.id ? "Hide" : "Show"} the other scores of ${whenText(run.started)}`}
                        onClick={() => setOpened(opened === run.id ? null : run.id)}
                      >
                        {opened === run.id ? "Hide" : "Show"}
                      </button>
                    </td>
                  )}
                </tr>
                {opened === run.id && (
                  <tr>
                    <td className="quality-others" colSpan={main.length + 2}>
                      <ul className="quality-lines">
                        {others.map(({ key, name, lowerIsBetter }) => (
                          <li key={key}><strong>{name}</strong><span>{score(run, key)}</span><small>{lowerIsBetter ? "Lower is better" : "Higher is better"}</small></li>
                        ))}
                      </ul>
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
