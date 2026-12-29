import { ASKS, ENOUGH, MEASURES, VERDICTS, changeOf, measuresOf, scoreText, type QualityRun, type Review, type Scores } from "../../services/quality";

const Meter = ({ value }: { value: number }) => (
  <span className="quality-meter" aria-hidden="true"><i style={{ width: 100 * Math.min(Math.max(value, 0), 1) + "%" }} /></span>
);

const direction = (lowerIsBetter: boolean) => (lowerIsBetter ? "Lower is better" : "Higher is better");

export function MeasureTiles({ run, before }: { run: QualityRun; before: QualityRun | undefined }) {
  const measures = measuresOf(run);

  return (
    <ul className={"quality-tiles" + (measures.length % 5 === 0 ? " is-five" : "")} aria-label="Scores of this run">
      {measures.map((measure) => {
        const { mean, scored } = run.means[measure.key];
        const change = changeOf(measure, run, before);
        const moved = change && before ? (mean ?? 0) - (before.means[measure.key].mean ?? 0) : 0;

        return (
          <li key={measure.key}>
            <strong>{measure.name}</strong>
            <span className="quality-now">
              <span className={"quality-score" + (mean === null ? " is-missing" : "")}>{scoreText(mean)}</span>
              {change && (
                <span className={"quality-change is-" + change}>
                  {change === "same" ? "About the same" : `${moved > 0 ? "▲" : "▼"} ${Math.abs(moved).toFixed(2)} ${change}`}
                </span>
              )}
            </span>
            {mean !== null && <Meter value={mean} />}
            <small>{measure.about}</small>
            <small>{direction(measure.lowerIsBetter)}, {scored} of {run.done} scored</small>
          </li>
        );
      })}
    </ul>
  );
}

// The person's answers over a run, and how often the AI judge says the same
export function PersonAndAi({ run }: { run: QualityRun }) {
  const judged = Object.values(run.reviews.correct).reduce((sum, count) => sum + count, 0);

  if (judged === 0) return null;

  const compared = Math.max(...Object.values(run.agreement).map((one) => one.compared));

  return (
    <>
      <ul className="quality-asks">
        {ASKS.map(({ key, text, like }) => {
          const counts = run.reviews[key];
          const same = run.agreement[key];

          return (
            <li key={key}>
              <strong>{text}</strong>
              <span className="quality-split" aria-hidden="true">
                {VERDICTS.map(({ value }) => counts[value] > 0 && <i key={value} className={"is-" + value} style={{ flexGrow: counts[value] }} />)}
              </span>
              <span>{VERDICTS.map(({ value }) => `${counts[value]} ${value}`).join(", ")}</span>
              <small>
                {same.compared > 0 ? `${MEASURES.find((one) => one.key === like)!.name}: you and the AI agree on ${same.agree} of ${same.compared}`
                  : "No AI score to compare with"}
              </small>
            </li>
          );
        })}
      </ul>
      {compared > 0 && compared < ENOUGH && <p className="system-quiet">Fewer than {ENOUGH} answers were compared: too few to tell if the AI judge can be trusted.</p>}
    </>
  );
}

// The scores of one answer, without those that do not fit its kind of question, beside what the person said about the same thing
export function AnswerScores({ scores, review }: { scores: Scores; review: Review }) {
  return (
    <ul className="quality-lines">
      {MEASURES.filter(({ key }) => scores[key] !== null).map(({ key, name, lowerIsBetter }) => {
        const asked = ASKS.find((one) => one.like === key);

        return (
          <li key={key}>
            <strong>{name}</strong>
            <span>{scoreText(scores[key])}</span>
            <small>{direction(lowerIsBetter)}{asked && `. You said: ${review[asked.key]}`}</small>
          </li>
        );
      })}
    </ul>
  );
}
