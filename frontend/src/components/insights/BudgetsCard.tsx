import { unitName } from "../../services/currencies";
import { budgetShare } from "../../services/insightsBudget";
import type { BudgetCardData } from "../../types";
import { budgetAlert, formatAmount } from "../budgetCards";

const money = (amount: string, unit: string) => formatAmount(amount) + (unit ? " " + unit : "");

// Every budget side by side, as it stands now. A budget counts everything saved in its list, so this card does
// not follow the month picker.
export function BudgetsCard({ budgets }: { budgets: BudgetCardData[] }) {
  return (
    <div className="insights-budgets">
      <ul aria-label="Budgets" className="insights-budget-list">
        {budgets.map((found) => {
          const card = { ...found, unit: unitName(found.unit), missing: found.missing.map(unitName) };
          const share = budgetShare(card);
          const alert = budgetAlert(card);
          const left = Math.abs(Number(card.remaining));

          return (
            <li key={card.list_id} className={"insights-budget" + (share.over ? " is-over" : "")}>
              <div className="insights-budget-head">
                <strong>{card.list_name}</strong>
                <span>{share.spentText}</span>
              </div>

              <div
                className="budget-card-bar"
                role="progressbar"
                aria-label={`${card.list_name}: ${share.percent}% of the budget used`}
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={share.percent}
              >
                <span style={{ width: share.percent + "%" }} />
              </div>

              <p className="insights-budget-left">
                {share.over ? `Over budget by ${money(String(left), card.unit)}` : `${money(card.remaining, card.unit)} left`}
                {card.checklist && Number(card.planned) > 0 && <> · Planned {money(card.planned, card.unit)}</>}
              </p>

              {!share.over && alert && <p className="budget-card-alert is-planned"><span aria-hidden="true">⚠</span> {alert.text}</p>}
              {card.missing.length > 0 && <p className="field-hint">Not counted yet, no rate for: {card.missing.join(", ")}</p>}
            </li>
          );
        })}
      </ul>

      <p className="insights-quiet">A budget covers everything saved in its list, not one month.</p>
    </div>
  );
}
