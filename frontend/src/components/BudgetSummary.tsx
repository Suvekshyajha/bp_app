import type { BudgetCardData } from "../types";
import { budgetAlert, formatAmount } from "./budgetCards";

function money(amount: string, unit: string): string {
  return formatAmount(amount) + (unit ? " " + unit : "");
}

// Where a list's budget stands, for the Tracker page: the sentence, a bar and the numbers.
// The items are not repeated here; the list below them is where they are ticked.
export function BudgetSummary({ card }: { card: BudgetCardData }) {
  const total = Number(card.budget);
  const percent = total > 0 ? Math.min(100, Math.max(0, (Number(card.spent) / total) * 100)) : 0;
  const left = card.over ? Math.abs(Number(card.remaining)) : Number(card.remaining);
  const alert = budgetAlert(card);

  return (
    <section className={"budget-card budget-summary" + (card.over ? " is-over" : "")} aria-label={"Budget for " + card.list_name}>
      <header className="budget-card-header">
        <p className="budget-card-title">Budget</p>
      </header>

      {alert && (
        <p className={"budget-card-alert is-" + alert.kind}>
          <span aria-hidden="true">⚠</span> {alert.text}
        </p>
      )}

      <p className="budget-card-sentence">{card.sentence}</p>

      <div
        className="budget-card-bar"
        role="progressbar"
        aria-label="Budget used"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(percent)}
      >
        <span style={{ width: percent + "%" }} />
      </div>

      <dl className="budget-card-numbers">
        <div><dt>Budget</dt><dd>{money(card.budget, card.unit)}</dd></div>
        <div><dt>Spent</dt><dd>{money(card.spent, card.unit)}</dd></div>
        {card.checklist && Number(card.planned) > 0 && (
          <div><dt>Planned</dt><dd>{money(card.planned, card.unit)}</dd></div>
        )}
        <div>
          <dt>{card.over ? "Over by" : "Left"}</dt>
          <dd>{money(String(left), card.unit)}</dd>
        </div>
      </dl>
    </section>
  );
}
