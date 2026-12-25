import { MOODS } from "../services/journalStats";
import { MoodFace } from "./MoodFace";

// How the user felt: one of five faces. Pressing the chosen one again clears it.
export function MoodPicker({
  value, onChange, disabled = false,
}: { value: number; onChange: (mood: number) => void; disabled?: boolean }) {
  return (
    <div className="mood-picker" role="radiogroup" aria-label="Mood">
      {MOODS.map((mood) => (
        <button
          key={mood.value}
          type="button"
          role="radio"
          aria-checked={value === mood.value}
          aria-label={mood.label}
          title={mood.label}
          disabled={disabled}
          className={"mood-btn mood-" + mood.value + (value === mood.value ? " is-on" : "")}
          onClick={() => onChange(value === mood.value ? 0 : mood.value)}
        >
          <MoodFace value={mood.value} />
        </button>
      ))}
    </div>
  );
}
