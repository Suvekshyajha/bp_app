import { useState } from "react";
import { Link } from "react-router-dom";
import { shortDay } from "../../services/insightsPeriod";
import type { IdleList, NoPrice } from "../../services/insightsSpending";
import { capital, money, plural } from "../../services/insightsSummary";
import type { ExpenseRecord } from "../../types";

const FIRST = 5; // lines shown before "Show all"

interface Line {
  id: string;
  name: string;
  about: string; // the day, and the list or what is missing
  value: string;
}

function Lines({ label, lines }: { label: string; lines: Line[] }) {
  const [all, setAll] = useState(false);

  return (
    <>
      <ul className="insights-entries" aria-label={label}>
        {(all ? lines : lines.slice(0, FIRST)).map((line) => (
          <li key={line.id}>
            <span>{line.name}<small>{line.about}</small></span>
            <b>{line.value}</b>
          </li>
        ))}
      </ul>
      {lines.length > FIRST && (
        <button type="button" className="insights-more" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${lines.length}`}
        </button>
      )}
    </>
  );
}

// The spending lists that add nothing to the total yet, each with the reason and a way to open it
export function IdleLists({ lists }: { lists: IdleList[] }) {
  return (
    <div className="insights-bought">
      <h3>Lists with nothing in the total</h3>
      <ul className="insights-entries" aria-label="Lists with nothing in the total">
        {lists.map((list) => (
          <li key={list.id}><span>{list.name}<small>{list.why}</small></span> <Link className="insights-open" to={"/expenses?list=" + encodeURIComponent(list.id)} aria-label={"Open " + list.name}>Open</Link></li>
        ))}
      </ul>
    </div>
  );
}

// What was bought, when and for how much, so nobody has to open the Tracker to see it
export function PurchaseList({ title = "What you bought", purchases, listNames, assumed }: {
  title?: string;
  purchases: ExpenseRecord[]; // the newest first
  assumed?: ReadonlySet<string>; // saved without a currency
  listNames: ReadonlyMap<string, string>; // the lists with spending in them
}) {
  return (
    <div className="insights-bought">
      <h3>{title}</h3>
      <Lines
        label={title}
        lines={purchases.map((record) => ({
          id: record.id, name: capital(record.category), value: money(record.amount, record.unit),
          about: [shortDay(record.entryDate), listNames.size > 1 && listNames.get(record.listId ?? ""), assumed?.has(record.id) && "no currency saved"].filter(Boolean).join(", "),
        }))}
      />
    </div>
  );
}

// What was saved in a spending list without a price: shown, with the reason why it is not in the total
export function NoPriceList({ items, href }: { items: NoPrice[]; href: string }) {
  return (
    <div className="insights-bought insights-noprice">
      <h3>Not in your total</h3>
      <Lines
        label="Not in your total"
        lines={items.map((item) => ({
          id: item.id, name: capital(item.title), value: money(item.amount, item.unit),
          about: `${item.days.length === 1 ? shortDay(item.days[0]) : plural(item.days.length, "day", "days")}, ${item.unit ? "no price saved" : "no currency saved"}`,
        }))}
      />
      <p className="insights-quiet">To count {items.length === 1 ? "it" : "them"}, save what you paid, such as 60 Rs. <Link to={href}>Add the price</Link></p>
    </div>
  );
}
