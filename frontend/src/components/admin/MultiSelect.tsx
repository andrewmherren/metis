import { useEffect, useRef, useState } from "react";

export interface Option {
  id: string;
  label: string;
}

/**
 * A dropdown of checkboxes: the chosen labels show on the button, and the list opens below
 * it. Closes on a click elsewhere or Escape. Used for picking groups (TECH_SPEC D55, D56).
 */
export default function MultiSelect({
  options,
  chosen,
  onChange,
  label,
  disabled = false,
  empty = "None",
}: {
  options: Option[];
  chosen: string[];
  onChange: (ids: string[]) => void;
  label: string; // for screen readers: what's being chosen
  disabled?: boolean;
  empty?: string; // shown when nothing is chosen
}) {
  const [open, setOpen] = useState(false);
  const boxRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    function away(event: MouseEvent) {
      if (!boxRef.current?.contains(event.target as Node)) setOpen(false);
    }
    function escape(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("mousedown", away);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  const names = options.filter((o) => chosen.includes(o.id)).map((o) => o.label);

  return (
    <div className="multi-select" ref={boxRef}>
      <button
        type="button"
        className="secondary multi-select-button"
        onClick={() => setOpen(!open)}
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label={`${label}: ${names.join(", ") || empty}`}
      >
        <span className="multi-select-value">{names.join(", ") || empty}</span>
        <span aria-hidden> ▾</span>
      </button>
      {open && !disabled && (
        <div className="multi-select-list" role="listbox" aria-multiselectable aria-label={label}>
          {options.map((option) => (
            <label key={option.id} className="small">
              <input
                type="checkbox"
                checked={chosen.includes(option.id)}
                onChange={(e) =>
                  onChange(
                    e.target.checked
                      ? [...chosen, option.id]
                      : chosen.filter((id) => id !== option.id),
                  )
                }
              />{" "}
              {option.label}
            </label>
          ))}
          {!options.length && <span className="muted small">No groups yet</span>}
        </div>
      )}
    </div>
  );
}
