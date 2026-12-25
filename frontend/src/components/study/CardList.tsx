import { useEffect, useState } from "react";
import { NotFoundError, UnauthorizedError, deleteCard, getCards, updateCard } from "../../api";
import { CARD_SORTS, arrangeCards, dueText, type CardSort } from "../../services/cardList";
import { localToday } from "../../services/localDay";
import { ask } from "../../services/confirm";
import type { StudyCard } from "../../types";
import { StudyIcon } from "../Icons";
import { SafeMarkdown } from "../SafeMarkdown";
import { CardForm } from "./CardForm";
import { CardSource } from "./FlashCard";
import { RateIt } from "./RateIt";
import { useSignedOut } from "./signedOut";
import { EmptyState, ErrorNote } from "./StudyNotes";

const MOST = 200; // the server lists at most this many at once
const filterOf = (key: string) => key.slice(key.indexOf(":") + 1);

// Every flashcard, or those of the ticked documents: read, edit, delete. `version` changes when cards were made
// somewhere else on the page, so the list is read again.
export function CardList({ chosen, version, onChanged }: { chosen: string[]; version: number; onChanged: () => void }) {
  const [onlyChosen, setOnlyChosen] = useState(false);
  const [found, setFound] = useState<{ key: string; cards: StudyCard[] } | null>(null);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<CardSort>("newest");
  const [again, setAgain] = useState(0); // goes up when the user asks to load the list once more
  const signedOut = useSignedOut();

  const narrow = onlyChosen && chosen.length > 0;
  const key = version + ":" + (narrow ? chosen.join(",") : "");

  useEffect(() => {
    let live = true;
    const ids = filterOf(key);

    Promise.all((ids ? ids.split(",") : [""]).map((id) => getCards(id))).then(
      (lists) => {
        if (!live) return;
        setFound({ key, cards: lists.flat() });
        setError("");
      },
      (e: unknown) => {
        if (!live) return;
        if (e instanceof UnauthorizedError) signedOut();
        setFound((old) => ({ key, cards: old && filterOf(old.key) === filterOf(key) ? old.cards : [] }));
        setError("Your flashcards could not be loaded. Please try again.");
      },
    );

    return () => {
      live = false;
    };
  }, [key, signedOut, again]);

  const change = (update: (cards: StudyCard[]) => StudyCard[]) => {
    setFound((current) => current && { ...current, cards: update(current.cards) });
    onChanged();
  };

  const remove = async (card: StudyCard) => {
    if (!(await ask({ title: "Delete this flashcard?", text: "This cannot be undone.", action: "Delete", danger: true }))) return;

    try {
      await deleteCard(card.id);
    } catch (e) {
      if (e instanceof UnauthorizedError) signedOut();
      if (!(e instanceof NotFoundError)) {
        setError("The flashcard could not be deleted. Please try again.");
        return;
      }
    }

    setError("");
    change((cards) => cards.filter((c) => c.id !== card.id));
  };

  // While the same list is read again the old one stays, so a card that is being edited keeps what was typed
  const loading = !found || filterOf(found.key) !== filterOf(key);
  const cards = loading ? [] : found.cards;
  const shown = arrangeCards(cards, search, sort, editing);
  const today = localToday();

  return (
    <div className="study-list">
      <div className="study-row">
        <fieldset className="study-modes">
          <legend className="sr-only">Which flashcards</legend>
          {[
            { value: false, label: "All cards" },
            { value: true, label: "From ticked documents" },
          ].map((item) => (
            <label key={item.label} className={narrow === item.value ? "is-on" : ""}>
              <input
                type="radio"
                name="study-cards"
                className="sr-only"
                checked={narrow === item.value}
                disabled={item.value && chosen.length === 0}
                onChange={() => setOnlyChosen(item.value)}
              />
              {item.label}
            </label>
          ))}
        </fieldset>
        {!loading && <span className="study-muted">{(shown.length < cards.length ? shown.length + " of " : "") + (cards.length === 1 ? "1 card" : cards.length + " cards")}</span>}
      </div>

      {cards.length > 0 && (
        <div className="study-find">
          <input
            type="search"
            name="card-search"
            aria-label="Search your cards"
            placeholder="Search your cards"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
          <select name="card-sort" aria-label="Sort cards" value={sort} onChange={(event) => setSort(event.target.value as CardSort)}>
            {CARD_SORTS.map((item) => (
              <option key={item.value} value={item.value}>
                {item.label}
              </option>
            ))}
          </select>
        </div>
      )}

      {error && <ErrorNote text={error} onRetry={() => setAgain((n) => n + 1)} />}
      {loading && <p className="study-muted">Loading your flashcards…</p>}
      {!loading && !error && cards.length === 0 && (
        <EmptyState icon={<StudyIcon />} title="No flashcards here yet">
          Tick a document and press Make flashcards, or write your own card.
        </EmptyState>
      )}
      {cards.length > 0 && shown.length === 0 && (
        <EmptyState
          icon={<StudyIcon />}
          title="No card matches"
          actions={
            <button type="button" className="study-button" onClick={() => setSearch("")}>
              Clear the search
            </button>
          }
        >
          Try fewer or other words.
        </EmptyState>
      )}

      <ul>
        {shown.map((card) => (
          <li key={card.id}>
            {editing === card.id ? (
              <CardForm
                title="Edit flashcard"
                initial={card}
                onCancel={() => setEditing(null)}
                onSave={async (text) => {
                  const after = await updateCard(card.id, text);
                  change((all) => all.map((c) => (c.id === card.id ? after : c)));
                  setEditing(null);
                }}
              />
            ) : (
              <article className="study-item">
                <details>
                  <summary>
                    {card.topic && <span className="flash-topic">{card.topic}</span>}
                    <span className="study-item-question">{card.question}</span>
                  </summary>
                  <SafeMarkdown text={card.answer} />
                  <CardSource card={card} />
                  {card.origin === "notes" && <RateIt kind="card" id={card.id} />}
                </details>
                <div className="study-item-foot">
                  <span className={"study-due" + (card.dueOn <= today ? " is-due" : "")}>{dueText(card.dueOn, today)}</span>
                  <button type="button" className="study-button" onClick={() => setEditing(card.id)}>
                    Edit
                  </button>
                  <button type="button" className="study-button study-button--danger" onClick={() => void remove(card)}>
                    Delete
                  </button>
                </div>
              </article>
            )}
          </li>
        ))}
      </ul>
      {!narrow && cards.length >= MOST && (
        <p className="study-muted">These are your newest {MOST} cards. Tick a document to see all of its cards.</p>
      )}
    </div>
  );
}
