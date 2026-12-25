import { useEffect, useState } from "react";
import { burst } from "../services/sparks";
import { UnauthorizedError, getBudget } from "../api";
import type { BudgetCardData, BudgetItem, BudgetTickResult } from "../types";
import { budgetAlert, formatAmount, hasNoPrice } from "./budgetCards";

const PRICE = /^\d{1,10}(\.\d{1,2})?$/;

function money(amount: string, unit: string): string {
  return formatAmount(amount) + (unit ? " " + unit : "");
}

// Where one list's budget stands, with its checklist when it has one. The newest
// card of a list is live: its items can be ticked, and it looks again when the
// window is focused. Older cards are read-only snapshots of what was true then.
export function BudgetCard({
  card,
  live,
  onTick,
  onAuthError,
}: {
  card: BudgetCardData;
  live: boolean;
  onTick?: (recordId: string, done: boolean, amount?: string) => Promise<BudgetTickResult>;
  onAuthError?: () => void;
}) {
  // A newer look at the same list (a tick, or the window gaining focus)
  const [fresh, setFresh] = useState<BudgetCardData | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [pricing, setPricing] = useState<BudgetItem | null>(null);
  const [price, setPrice] = useState("");

  const canTick = live && !!onTick;
  const shown = canTick && fresh && fresh.as_of > card.as_of ? fresh : card;

  useEffect(() => {
    if (!canTick) return;

    const refresh = () => {
      getBudget(card.list_id)
        .then((latest) => setFresh(latest))
        .catch(() => {
          // the budget was removed or the server is busy: keep what is shown
        });
    };

    window.addEventListener("focus", refresh);

    return () => window.removeEventListener("focus", refresh);
  }, [canTick, card.list_id]);

  const send = (item: BudgetItem, done: boolean, amount?: string) => {
    if (!onTick) return;

    setBusy(true);
    setNotice("");

    onTick(item.id, done, amount)
      .then((result) => {
        if (result.card) setFresh(result.card);

        // Text with no message added to the chat is a question: the item needs a price and stays unticked
        if (!result.message_id && result.text) {
          setNotice(result.text);
          setPricing(item);
          return;
        }

        setPricing(null);
        setPrice("");
        if (done) burst();
      })
      .catch((problem: unknown) => {
        if (problem instanceof UnauthorizedError) onAuthError?.();
        else setNotice("Could not update the item. Please try again.");
      })
      .finally(() => setBusy(false));
  };

  const toggle = (item: BudgetItem) => {
    // Only the live card ticks; a snapshot never changes anything
    if (!canTick || busy) return;

    if (!item.done && hasNoPrice(item.amount)) {
      // Ask before ticking: the budget cannot use an item with no price
      setPricing(item);
      setPrice("");
      setNotice("How much was the " + item.name + "?");
      return;
    }

    send(item, !item.done);
  };

  const priceOk = PRICE.test(price.trim()) && Number(price) > 0;
  const total = Number(shown.budget);
  const percent = total > 0 ? Math.min(100, Math.max(0, (Number(shown.spent) / total) * 100)) : 0;
  const left = shown.over ? Math.abs(Number(shown.remaining)) : Number(shown.remaining);
  const alert = budgetAlert(shown);

  return (
    <section className={"budget-card" + (shown.over ? " is-over" : "") + (canTick ? "" : " is-snapshot")} aria-label={"Budget for " + shown.list_name}>
      <header className="budget-card-header">
        <p className="budget-card-title">{shown.list_name}</p>
        {!canTick && (
          <p className="budget-card-asof">As of {new Date(shown.as_of).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}</p>
        )}
      </header>

      {alert && (
        <p className={"budget-card-alert is-" + alert.kind}>
          <span aria-hidden="true">⚠</span> {alert.text}
        </p>
      )}

      <p className="budget-card-sentence">{shown.sentence}</p>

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
        <div><dt>Budget</dt><dd>{money(shown.budget, shown.unit)}</dd></div>
        <div><dt>Spent</dt><dd>{money(shown.spent, shown.unit)}</dd></div>
        {shown.checklist && Number(shown.planned) > 0 && (
          <div><dt>Planned</dt><dd>{money(shown.planned, shown.unit)}</dd></div>
        )}
        <div>
          <dt>{shown.over ? "Over by" : "Left"}</dt>
          <dd>{money(String(left), shown.unit)}</dd>
        </div>
      </dl>

      {shown.checklist && shown.items.length > 0 && (
        <ul className="budget-card-items">
          {shown.items.map((item) => (
            <li key={item.id} className={item.done ? "is-done" : ""}>
              <label>
                <input
                  type="checkbox"
                  checked={item.done}
                  disabled={!canTick || busy}
                  onChange={() => toggle(item)}
                />
                <span className="budget-card-item-name">{item.name}</span>
                <span className="budget-card-item-amount">
                  {hasNoPrice(item.amount) ? "no price yet" : money(item.amount, item.unit)}
                </span>
              </label>
            </li>
          ))}
        </ul>
      )}

      {canTick && pricing && (
        <form
          className="budget-card-price"
          onSubmit={(event) => {
            event.preventDefault();
            if (priceOk) send(pricing, true, price.trim());
          }}
        >
          <label>
            <span>{notice || "How much was the " + pricing.name + "?"}</span>
            <input
              type="text"
              inputMode="decimal"
              value={price}
              onChange={(event) => setPrice(event.target.value)}
              aria-label={"Price of " + pricing.name}
              disabled={busy}
              autoFocus
            />
          </label>
          <button type="submit" disabled={!priceOk || busy}>Tick off</button>
          <button type="button" className="budget-card-cancel" onClick={() => { setPricing(null); setNotice(""); }} disabled={busy}>
            Cancel
          </button>
        </form>
      )}

      {notice && !pricing && <p className="budget-card-notice" role="status">{notice}</p>}
    </section>
  );
}
