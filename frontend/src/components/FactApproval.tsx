import { useEffect, useState } from "react";
import type { BudgetCardData, FactProposal, ProposedFact, ReminderResult, TrackerList } from "../types";
import { UnauthorizedError, getTrackerLists, resolveFactProposal } from "../api";
import { NO_UNIT, MAX_CATEGORY_CHARS, MAX_UNIT_CHARS, cleanCategory, cleanUnit, parseAmount } from "../services/expenseText";
import { localDate, readableDate } from "../services/journalText";
import { repeatText, type Repeat } from "../services/reminders";

const MAX_FACT_CHARS = 300;
const MAX_ENTRY_CHARS = 2000;
const MAX_TITLE_CHARS = 200;

interface Choice {
  approve: boolean;
  text: string;
  title: string;
  date: string;
  amount: string; // number records only
  unit: string;
  category: string;
  listId: string;
  sets: string; // workouts only
  reps: string;
  weight: string;
  weight_unit: string;
  minutes: string;
  time: string; // reminders only
}

// The workout boxes: what is typed, and what counts as valid (empty clears it)
const WORKOUT_FIELDS = [
  { key: "sets", label: "Sets", valid: /^([1-9]\d{0,2})?$/ },
  { key: "reps", label: "Reps", valid: /^([1-9]\d{0,3})?$/ },
  { key: "weight", label: "Weight", valid: /^(\d{1,4}(\.\d{1,2})?)?$/ },
  { key: "weight_unit", label: "Weight unit", valid: /^.{0,10}$/ },
  { key: "minutes", label: "Minutes", valid: /^([1-9]\d{0,3})?$/ },
] as const;

type WorkoutKey = (typeof WORKOUT_FIELDS)[number]["key"];

const proposed = (item: ProposedFact, key: WorkoutKey) => String(item[key] || "");

const DAY = /^\d{4}-\d{2}-\d{2}$/;
const isJournal = (item: ProposedFact) => item.kind === "journal";
const isReminder = (item: ProposedFact) => item.kind === "reminder";
const isRecord = (item: ProposedFact) => item.kind === "record";

// What one question suggests keeping, in separate groups: number records
// (an amount, unit, category and day), journal entries (things that happened
// on a day) and facts about the user (lasting truths). Nothing is saved until
// the user picks what to keep, and may change it first.
export function FactApproval({
  proposal,
  onResolved,
  onAuthError,
}: {
  proposal: FactProposal;
  onResolved: (remembered: string[], journaled: number, recorded: number, listId?: string, cards?: BudgetCardData[], reminder?: ReminderResult) => void;
  onAuthError?: () => void;
}) {
  const [choices, setChoices] = useState<Choice[]>(() =>
    proposal.items.map((item) => ({
      approve: true, text: item.text, title: item.title ?? "", date: item.date ?? "",
      amount: item.detail_text && Number(item.amount) === 0 ? "" : (item.amount ?? ""), // a workout may have none
      unit: item.unit ?? "", category: item.category ?? "", listId: item.list_id ?? "",
      sets: proposed(item, "sets"), reps: proposed(item, "reps"), weight: proposed(item, "weight"),
      weight_unit: proposed(item, "weight_unit"), minutes: proposed(item, "minutes"), time: item.time ?? "",
    })),
  );
  const [editing, setEditing] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [today] = useState(() => localDate(new Date()));

  // The user's lists, so a record can be moved before it is saved
  const [lists, setLists] = useState<TrackerList[]>([]);
  const needsLists = proposal.items.some((item) => isRecord(item) && item.list_id);

  useEffect(() => {
    if (needsLists) getTrackerLists().then(setLists).catch(() => {}); // the card then just names the list
  }, [needsLists]);

  const onChecklist = (choice: Choice) => lists.some((list) => list.id === choice.listId && list.checklist);

  const change = (position: number, update: Partial<Choice>) =>
    setChoices((current) =>
      current.map((choice, index) => (index === position ? { ...choice, ...update } : choice)),
    );

  const keepable = (item: ProposedFact, choice: Choice) => {
    if (!choice.approve) return false;

    if (isRecord(item)) {
      const detailOk = !item.detail_text || WORKOUT_FIELDS.every(({ key, valid }) => valid.test(choice[key].trim()));
      return detailOk && amountOk(item, choice) && cleanCategory(choice.category) !== "" && DAY.test(choice.date);
    }

    return choice.text.trim().length > 0 && (!isJournal(item) || DAY.test(choice.date)) &&
      (!isReminder(item) || (DAY.test(choice.date) && choice.time !== ""));
  };

  // A workout may have no amount (the details are what is logged); any other record needs one
  const amountOk = (item: ProposedFact, choice: Choice) =>
    parseAmount(choice.amount) !== null ||
    (!!item.detail_text && choice.amount.trim() === "") ||
    // an item on a checklist needs no price
    (onChecklist(choice) && (choice.amount.trim() === "" || Number(choice.amount) === 0));

  // Only what the user changed on a record is sent; a cleared unit is sent as NO_UNIT
  const recordEdits = (item: ProposedFact, choice: Choice) => {
    const amount = parseAmount(choice.amount);
    const unit = cleanUnit(choice.unit);
    const category = cleanCategory(choice.category);

    return {
      ...(amount !== null && Number(amount) !== Number(item.amount) ? { amount } : {}),
      ...(unit !== (item.unit ?? "") ? { unit: unit || NO_UNIT } : {}),
      ...(category !== item.category ? { category } : {}),
      ...(choice.date !== item.date ? { date: choice.date } : {}),
      ...(choice.listId !== (item.list_id ?? "") ? { list_id: choice.listId } : {}),
      ...Object.fromEntries(
        WORKOUT_FIELDS.filter(({ key }) => item.detail_text && choice[key].trim() !== proposed(item, key))
          .map(({ key }) => [key, choice[key].trim() || NO_UNIT]),
      ),
    };
  };

  const finish = (approveAny: boolean) => {
    setBusy(true);
    setError("");

    const decisions = proposal.items.map((item, position) => {
      const choice = choices[position];
      const approve = approveAny && keepable(item, choice);
      const text = choice.text.trim();
      const title = choice.title.trim();

      if (!approve) return { index: item.index, approve };

      if (isRecord(item)) return { index: item.index, approve, ...recordEdits(item, choice) };

      return {
        index: item.index,
        approve,
        ...(isJournal(item) && title !== (item.title ?? "") ? { title } : {}),
        ...(text !== item.text ? { text } : {}),
        ...((isJournal(item) || isReminder(item)) && choice.date !== item.date ? { date: choice.date } : {}),
        ...(isReminder(item) && choice.time !== item.time ? { time: choice.time } : {}),
      };
    });

    // The list the saved records went to, when they all went to one
    const savedLists = [...new Set(
      proposal.items.flatMap((item, position) =>
        isRecord(item) && decisions[position].approve ? [choices[position].listId || item.list_id] : []),
    )];
    const listId = savedLists.length === 1 ? savedLists[0] : undefined;

    resolveFactProposal(proposal.thread_id, decisions)
      .then((result) => {
        // The budgets of the lists the records went into come last, and only when there are some
        const cards = result.cards ?? [];

        if (result.reminder) onResolved(result.remembered, result.journaled, result.recorded, listId, cards, result.reminder);
        else if (cards.length > 0) onResolved(result.remembered, result.journaled, result.recorded, listId, cards);
        else if (listId) onResolved(result.remembered, result.journaled, result.recorded, listId);
        else onResolved(result.remembered, result.journaled, result.recorded);
      })
      .catch((problem: unknown) => {
        if (problem instanceof UnauthorizedError) onAuthError?.();
        else setError("Could not save your choice. Please try again.");
        setBusy(false);
      });
  };

  const positions = proposal.items.map((item, position) => ({ item, position }));
  const records = positions.filter(({ item }) => isRecord(item));
  const entries = positions.filter(({ item }) => isJournal(item));
  const reminders = positions.filter(({ item }) => isReminder(item)); // always alone on its card
  const facts = positions.filter(({ item }) => !isJournal(item) && !isRecord(item) && !isReminder(item));
  const chosen = positions.filter(({ item, position }) => keepable(item, choices[position])).length;
  const all = chosen === proposal.items.length;

  const onlyRecords = records.length > 0 && entries.length === 0 && facts.length === 0;
  const onlyFacts = facts.length > 0 && entries.length === 0 && records.length === 0;
  const onlyEntries = entries.length > 0 && facts.length === 0 && records.length === 0;

  let saveLabel: string;
  if (reminders.length) saveLabel = "Set reminder";
  else if (onlyRecords) saveLabel = chosen <= 1 ? "Save record" : `Save ${chosen} records`;
  else if (onlyFacts) saveLabel = all ? "Remember" : `Remember ${chosen}`;
  else if (onlyEntries) saveLabel = all ? "Save to journal" : `Save ${chosen} to journal`;
  else saveLabel = all ? "Save" : `Save ${chosen}`;

  let sectionLabel = "Records to save";
  if (reminders.length) sectionLabel = "Reminder to set";
  else if (facts.length) sectionLabel = "Facts to remember";
  else if (entries.length) sectionLabel = "Journal entries to save";

  return (
    <section className="fact-approval" aria-label={sectionLabel}>
      {records.length > 0 && (
        <div role="group" aria-labelledby={proposal.thread_id + "-records"} className="fact-approval-group">
          <p className="fact-approval-title" id={proposal.thread_id + "-records"}>Save these records?</p>
          <ul className="fact-approval-list">
            {records.map(({ item, position }) => {
              const choice = choices[position];
              const badAmount = choice.approve && !amountOk(item, choice);

              return (
                <li key={item.index} className={"record-proposal " + (choice.approve ? "" : "is-rejected")}>
                  <label className="fact-approval-check">
                    <input name="approve-record"
                      type="checkbox"
                      checked={choice.approve}
                      disabled={busy}
                      onChange={(event) => change(position, { approve: event.target.checked })}
                    />
                    <span className="sr-only">Save this record</span>
                  </label>
                  <div className="fact-approval-body">
                    <span className="record-proposal-fields">
                      <label className="record-field">
                        <span>Amount</span>
                        <input name="record-amount"
                          className="fact-approval-input record-amount"
                          type="text"
                          inputMode="decimal"
                          value={choice.amount}
                          aria-invalid={badAmount}
                          disabled={busy || !choice.approve}
                          onChange={(event) => change(position, { amount: event.target.value })}
                        />
                      </label>
                      <label className="record-field">
                        <span>Unit</span>
                        <input name="record-unit"
                          className="fact-approval-input record-unit"
                          type="text"
                          value={choice.unit}
                          maxLength={MAX_UNIT_CHARS}
                          placeholder="no unit"
                          disabled={busy || !choice.approve}
                          onChange={(event) => change(position, { unit: event.target.value })}
                        />
                      </label>
                      <label className="record-field">
                        <span>Category</span>
                        <input name="record-category"
                          className="fact-approval-input record-category"
                          type="text"
                          value={choice.category}
                          maxLength={MAX_CATEGORY_CHARS}
                          disabled={busy || !choice.approve}
                          onChange={(event) => change(position, { category: event.target.value })}
                        />
                      </label>
                    </span>
                    {item.detail_text && (
                      <span className="record-proposal-fields">
                        {WORKOUT_FIELDS.map(({ key, label, valid }) => (
                          <label key={key} className="record-field">
                            <span>{label}</span>
                            <input name={"record-" + key}
                              className="fact-approval-input"
                              type="text"
                              inputMode={key === "weight_unit" ? "text" : "decimal"}
                              value={choice[key]}
                              maxLength={10}
                              aria-invalid={!valid.test(choice[key].trim())}
                              disabled={busy || !choice.approve}
                              onChange={(event) => change(position, { [key]: event.target.value })}
                            />
                          </label>
                        ))}
                      </span>
                    )}
                    <span className="record-proposal-day">
                      <label className="record-field">
                        <span>Date</span>
                        <input name="record-date"
                          type="date"
                          value={choice.date}
                          max={today}
                          disabled={busy || !choice.approve}
                          onChange={(event) => change(position, { date: event.target.value })}
                        />
                      </label>
                      {choice.date && (
                        <span>
                          {item.date_assumed && choice.date === item.date ? "Today (you didn't say a day)" : readableDate(choice.date)}
                        </span>
                      )}
                    </span>
                    {item.list_name && (lists.length > 1 && item.op !== "update" ? (
                      <label className="record-field record-list">
                        <span>Save to</span>
                        <select
                          name="record-list"
                          className="fact-approval-input"
                          value={choice.listId}
                          aria-label="List"
                          disabled={busy || !choice.approve}
                          onChange={(event) => change(position, { listId: event.target.value })}
                        >
                          {lists.map((list) => <option key={list.id} value={list.id}>{list.name}</option>)}
                        </select>
                      </label>
                    ) : (
                      <span className="fact-approval-previous">Saving to {item.list_name}</span>
                    ))}
                    {item.previous && <span className="fact-approval-previous">Was: {item.previous}</span>}
                    {badAmount && (
                      <span className="fact-approval-previous is-problem" role="alert">Enter an amount above 0 with up to 2 decimals.</span>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {entries.length > 0 && (
        <div role="group" aria-labelledby={proposal.thread_id + "-journal"} className="fact-approval-group">
          <p className="fact-approval-title" id={proposal.thread_id + "-journal"}>Save to your journal?</p>
          <ul className="fact-approval-list">
            {entries.map(({ item, position }) => {
              const choice = choices[position];

              return (
                <li key={item.index} className={"journal-proposal " + (choice.approve ? "" : "is-rejected")}>
                  <label className="fact-approval-check">
                    <input name="approve-entry"
                      type="checkbox"
                      checked={choice.approve}
                      disabled={busy}
                      onChange={(event) => change(position, { approve: event.target.checked })}
                    />
                    <span className="sr-only">Save this entry</span>
                  </label>
                  <div className="fact-approval-body">
                    <input name="entry-title"
                      className="fact-approval-input journal-proposal-title"
                      type="text"
                      value={choice.title}
                      maxLength={MAX_TITLE_CHARS}
                      aria-label="Entry title"
                      disabled={busy || !choice.approve}
                      onChange={(event) => change(position, { title: event.target.value })}
                    />
                    <textarea name="entry-text"
                      className="fact-approval-input journal-proposal-text"
                      value={choice.text}
                      maxLength={MAX_ENTRY_CHARS}
                      rows={2}
                      aria-label="Entry text"
                      disabled={busy || !choice.approve}
                      onChange={(event) => change(position, { text: event.target.value })}
                    />
                    <span className="journal-proposal-date">
                      <input name="entry-date"
                        type="date"
                        value={choice.date}
                        max={today}
                        aria-label="Entry date"
                        disabled={busy || !choice.approve}
                        onChange={(event) => change(position, { date: event.target.value })}
                      />
                      {choice.date && <span>{readableDate(choice.date)}</span>}
                    </span>
                    {item.previous && <span className="fact-approval-previous">Was: {item.previous}</span>}
                    {item.date_unsure && choice.date === item.date && (
                      <span className="fact-approval-previous">No clear day in your message: please check the date.</span>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {reminders.map(({ item, position }) => {
        const choice = choices[position];

        return (
          <div key={item.index} role="group" aria-labelledby={proposal.thread_id + "-reminder"} className="fact-approval-group">
            <p className="fact-approval-title" id={proposal.thread_id + "-reminder"}>Set this reminder?</p>
            <div className="fact-approval-body reminder-proposal">
              <label className="record-field">
                <span>Remind me to</span>
                <input name="reminder-text" className="fact-approval-input" type="text" value={choice.text} maxLength={200}
                  disabled={busy} onChange={(event) => change(position, { text: event.target.value })} />
              </label>
              <span className="record-proposal-fields">
                <label className="record-field">
                  <span>{item.repeat === "none" ? "Day" : "From"}</span>
                  <input name="reminder-day" className="fact-approval-input" type="date" min={today} value={choice.date}
                    disabled={busy} onChange={(event) => change(position, { date: event.target.value })} />
                </label>
                <label className="record-field">
                  <span>Time</span>
                  <input name="reminder-time" className="fact-approval-input" type="time" value={choice.time}
                    disabled={busy} onChange={(event) => change(position, { time: event.target.value })} />
                </label>
              </span>
              <span className="fact-approval-previous">
                {choice.date && readableDate(choice.date)}
                {item.repeat !== "none" && ", " + repeatText(item.repeat as Repeat).toLowerCase()}
              </span>
            </div>
          </div>
        );
      })}

      {facts.length > 0 && (
        <div role="group" aria-labelledby={proposal.thread_id + "-facts"} className="fact-approval-group">
          <p className="fact-approval-title" id={proposal.thread_id + "-facts"}>Remember this about you?</p>
          <ul className="fact-approval-list">
            {facts.map(({ item, position }) => {
              const choice = choices[position];

              return (
                <li key={item.index} className={choice.approve ? "" : "is-rejected"}>
                  <label className="fact-approval-check">
                    <input name="approve-fact"
                      type="checkbox"
                      checked={choice.approve}
                      disabled={busy}
                      onChange={(event) => change(position, { approve: event.target.checked })}
                    />
                    <span className="sr-only">Keep this fact</span>
                  </label>

                  <div className="fact-approval-body">
                    {editing === position ? (
                      <input name="fact-text"
                        className="fact-approval-input"
                        type="text"
                        value={choice.text}
                        maxLength={MAX_FACT_CHARS}
                        aria-label="Edit fact"
                        autoFocus
                        onChange={(event) => change(position, { text: event.target.value })}
                        onBlur={() => setEditing(null)}
                        onKeyDown={(event) => {
                          if (event.key === "Enter" || event.key === "Escape") {
                            event.preventDefault();
                            event.stopPropagation();
                            setEditing(null);
                          }
                        }}
                      />
                    ) : (
                      <span className="fact-approval-text">{choice.text}</span>
                    )}
                    {item.previous && (
                      <span className="fact-approval-previous">
                        {item.op === "replace" ? "Replaces" : "Updates"}: {item.previous}
                      </span>
                    )}
                  </div>

                  {editing !== position && (
                    <button
                      type="button"
                      className="fact-approval-edit"
                      disabled={busy}
                      onClick={() => setEditing(position)}
                    >
                      Edit
                    </button>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {error && <p className="memory-error" role="alert">{error}</p>}

      <div className="fact-approval-actions">
        <button type="button" className="fact-approval-save" disabled={busy || chosen === 0} onClick={() => finish(true)}>
          {saveLabel}
        </button>
        <button type="button" disabled={busy} onClick={() => finish(false)}>
          {facts.length === proposal.items.length ? "Don't remember" : "Not now"}
        </button>
      </div>
    </section>
  );
}
