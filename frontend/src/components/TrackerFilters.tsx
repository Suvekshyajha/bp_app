import type { DateFilter } from "../services/journalText";

const FILTERS: { id: DateFilter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "week", label: "This week" },
  { id: "month", label: "This month" },
];

// Which records are shown: a period or the user's own dates, and a category
export function TrackerFilters({ filter, from, to, categoryText, onFilter, onFrom, onTo, onCategory, onClear }: {
  filter: DateFilter;
  from: string;
  to: string;
  categoryText: string;
  onFilter: (filter: DateFilter) => void;
  onFrom: (day: string) => void;
  onTo: (day: string) => void;
  onCategory: (text: string) => void;
  onClear: () => void;
}) {
  const custom = from !== "" || to !== "";
  const backwards = from !== "" && to !== "" && from > to;

  return (
    <section className="tracker-filters" aria-label="Filters">
      <div className="journal-filters" role="group" aria-label="Filter by date">
        {FILTERS.map((item) => (
          <button key={item.id} type="button" aria-pressed={filter === item.id && !custom} onClick={() => onFilter(item.id)}>
            {item.label}
          </button>
        ))}
      </div>
      <details className="journal-filter-box">
        <summary className={custom || categoryText !== "" ? "is-set" : undefined}>Dates and category</summary>
        <div className="expense-filter-row">
          <div className="expense-field">
            <label htmlFor="expense-from">From</label>
            <input id="expense-from" type="date" value={from} max={to || undefined} aria-invalid={backwards} aria-describedby={backwards ? "expense-dates" : undefined} onChange={(event) => onFrom(event.target.value)} />
          </div>
          <div className="expense-field">
            <label htmlFor="expense-to">To</label>
            <input id="expense-to" type="date" value={to} min={from || undefined} aria-invalid={backwards} aria-describedby={backwards ? "expense-dates" : undefined} onChange={(event) => onTo(event.target.value)} />
          </div>
          <div className="expense-field">
            <label htmlFor="expense-filter-category">Filter by category</label>
            <input id="expense-filter-category" type="text" maxLength={40} autoComplete="off"
              value={categoryText} onChange={(event) => onCategory(event.target.value)} />
          </div>
        </div>
      </details>
      {(filter !== "all" || custom || categoryText !== "") && (
        <button type="button" className="doc-link" onClick={onClear}>Clear filters</button>
      )}
      {backwards && <p className="expense-hint is-problem" id="expense-dates" role="alert">The From date is after the To date, so nothing can match.</p>}
    </section>
  );
}
