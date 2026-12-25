import type { DateFilter } from "../services/journalText";
import { MOODS } from "../services/journalStats";
import { MoodFace } from "./MoodFace";

const FILTERS: { id: DateFilter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "week", label: "This week" },
  { id: "month", label: "This month" },
];

// The date, mood and tag the entries are narrowed to, closed until wanted. `filter` is null while a day of the
// calendar is chosen instead.
export function JournalFilters({ filter, onFilter, mood, onMood, tag: chosenTag, onTag, tags, moreTags, onAllTags }: {
  filter: DateFilter | null;
  onFilter: (filter: DateFilter) => void;
  mood: number;
  onMood: (mood: number) => void;
  tag: string;
  onTag: (tag: string) => void;
  tags: string[];
  moreTags: boolean;
  onAllTags?: () => void;
}) {
  const filtersOn = [filter !== null && filter !== "all", mood, chosenTag].filter(Boolean).length;

  return (
    <details className="journal-filter-box">
      <summary className={filtersOn > 0 ? "is-set" : undefined}>Filter{filtersOn > 0 ? ` (${filtersOn} on)` : ""}</summary>
      <div>
        <div className="journal-filters" role="group" aria-label="Filter by date">
          <span aria-hidden="true">Date</span>
          {FILTERS.map((item) => (
            <button key={item.id} type="button" aria-pressed={filter === item.id} onClick={() => onFilter(item.id)}>
              {item.label}
            </button>
          ))}
        </div>

        <div className="journal-filters" role="group" aria-label="Filter by mood">
          <span aria-hidden="true">Mood</span>
          {MOODS.map((item) => (
            <button
              key={item.value}
              type="button"
              aria-label={item.label}
              title={item.label}
              aria-pressed={mood === item.value}
              onClick={() => onMood(mood === item.value ? 0 : item.value)}
            >
              <MoodFace value={item.value} />
            </button>
          ))}
        </div>
        {(tags.length > 0 || moreTags) && (
          <div className="journal-filters" role="group" aria-label="Filter by tag">
            <span aria-hidden="true">Tag</span>
            {tags.map((tag) => (
              <button key={tag} type="button" aria-pressed={chosenTag === tag} onClick={() => onTag(chosenTag === tag ? "" : tag)}>
                #{tag}
              </button>
            ))}
            {onAllTags && (
              <button type="button" onClick={onAllTags}>All tags</button>
            )}
          </div>
        )}
      </div>
    </details>
  );
}
