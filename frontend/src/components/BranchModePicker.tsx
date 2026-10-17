import type { BranchMode } from "../api";

const MODES: { value: BranchMode; title: string; description: string }[] = [
  {
    value: "branch",
    title: "One branch at a time",
    description: "Pick a branch when there's a choice, then follow it until it's done.",
  },
  {
    value: "fork",
    title: "Ask me at every fork",
    description: "Whenever an idea opens up more than one next step, you choose.",
  },
];

interface Props {
  value: BranchMode;
  onChange: (mode: BranchMode) => void;
}

export default function BranchModePicker({ value, onChange }: Props) {
  return (
    <div className="mode-picker" role="radiogroup">
      {MODES.map((mode) => (
        <label key={mode.value} className={`mode ${value === mode.value ? "selected" : ""}`}>
          <input
            type="radio"
            name="branch-mode"
            checked={value === mode.value}
            onChange={() => onChange(mode.value)}
          />
          <strong>{mode.title}</strong>
          <span className="muted small">{mode.description}</span>
        </label>
      ))}
    </div>
  );
}
