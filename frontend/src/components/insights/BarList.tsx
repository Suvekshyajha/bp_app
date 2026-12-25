import { useId, useState, type CSSProperties } from "react";
import { ChevronDownIcon } from "../Icons";
import { shortDay } from "../../services/insightsPeriod";
import { capital } from "../../services/insightsSummary";
import type { ExpenseRecord } from "../../types";

const FIRST = 6; // lines shown before "Show all"

export interface BarRow {
  title: string;
  value: string; // the number, as it is read
  note?: string; // a few quiet words after it
  change?: string; // against the month before, only when there is something to compare with
  color?: string; // the colour of its slice in the circle above
  size: number; // how long the bar is against the others
  entries: ExpenseRecord[]; // what the number is made of, the newest first
}

function ShowAll({ all, count, what, onChange }: { all: boolean; count: number; what: string; onChange: (all: boolean) => void }) {
  if (count <= FIRST) return null;

  return (
    <button type="button" className="insights-more" aria-expanded={all} onClick={() => onChange(!all)}>
      {all ? "Show fewer" : `Show all ${count} ${what}`}
    </button>
  );
}

function Entries({ row, id, named, describe }: { row: BarRow; id: string; named: boolean; describe: (entry: ExpenseRecord) => string }) {
  const [all, setAll] = useState(false);

  return (
    <div id={id} className="insights-opened">
      <ul className="insights-entries" aria-label={`${capital(row.title)}: entries`}>
        {(all ? row.entries : row.entries.slice(0, FIRST)).map((entry) => (
          <li key={entry.id}>
            <span>{named && capital(entry.category) + ", "}{shortDay(entry.entryDate)}</span>
            <b>{describe(entry)}</b>
          </li>
        ))}
      </ul>
      <ShowAll all={all} count={row.entries.length} what="entries" onChange={setAll} />
    </div>
  );
}

// One bar per row, as long as its part of the biggest one. A row opens to the entries behind its number.
export function BarList({ rows, label, what, tone, named = false, describe }: {
  rows: BarRow[];
  label: string;
  what: string; // "categories", for "Show all 9 categories"
  tone: "money" | "trained";
  named?: boolean; // a row holds entries of different names, so each says its own
  describe: (entry: ExpenseRecord) => string;
}) {
  const [all, setAll] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const id = useId();
  const largest = Math.max(0, ...rows.map((row) => row.size));

  return (
    <div className={"insights-part is-" + tone}>
      <ul className="insights-bars" aria-label={label}>
        {(all ? rows : rows.slice(0, FIRST)).map((row, index) => (
          <li key={row.title} style={row.color ? ({ "--tone": row.color } as CSSProperties) : undefined}>
            <button
              type="button" className={"insights-row" + (row.color ? " has-slice" : "")} aria-expanded={open === row.title} aria-controls={open === row.title ? id + index : undefined}
              onClick={() => setOpen(open === row.title ? null : row.title)}
            >
              <strong>{capital(row.title)}</strong>
              <span className="insights-amount"><b>{row.value}</b>{row.note && " " + row.note}</span>
              <ChevronDownIcon />
              <span className="insights-bar" aria-hidden="true"><i style={{ width: (largest ? (100 * row.size) / largest : 0) + "%" }} /></span>
              {row.change && <span className="insights-change">{row.change}</span>}
            </button>
            {open === row.title && <Entries row={row} id={id + index} named={named} describe={describe} />}
          </li>
        ))}
      </ul>
      <ShowAll all={all} count={rows.length} what={what} onChange={setAll} />
    </div>
  );
}
