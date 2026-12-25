// Charts show one unit at a time: different currencies are never added together
export function UnitSwitch({ units, value, onChange, label = "Unit shown in the chart", nameOf = (unit) => unit }: {
  units: string[];
  value: string;
  onChange: (unit: string) => void;
  label?: string;
  nameOf?: (unit: string) => string;
}) {
  if (units.length < 2) return null;

  return (
    <div className="tracker-units" role="group" aria-label={label}>
      {units.map((unit) => (
        <button key={unit} type="button" aria-pressed={unit === value} onClick={() => onChange(unit)}>{nameOf(unit) || "no unit"}</button>
      ))}
    </div>
  );
}
