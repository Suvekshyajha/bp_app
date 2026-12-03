import { GlobeIcon } from "./Icons";
import type { WebChoice } from "./webMode";

const CHOICES: { value: WebChoice; label: string; hint: string }[] = [
  { value: "off", label: "Off", hint: "Nothing is searched online" },
  { value: "auto", label: "Auto", hint: "Searches online only when a question needs it" },
  { value: "always", label: "Once", hint: "Searches online for the next question only" },
];

export function WebSearchSwitch({
  value,
  onChange,
}: {
  value: WebChoice;
  onChange: (value: WebChoice) => void;
}) {
  return (
    <div className={"web-switch" + (value === "off" ? "" : " is-on")} role="radiogroup" aria-label="Web search">
      <span className="web-switch-name" aria-hidden="true">
        <GlobeIcon />
        <span>Web</span>
      </span>
      {CHOICES.map((choice) => (
        <label key={choice.value} className="web-switch-choice" title={choice.hint}>
          <input
            type="radio"
            name="web-search"
            className="sr-only"
            checked={value === choice.value}
            onChange={() => onChange(choice.value)}
          />
          <span>{choice.label}</span>
        </label>
      ))}
    </div>
  );
}
