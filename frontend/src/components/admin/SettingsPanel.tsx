import { useEffect, useState } from "react";

import { api, type Knob } from "../../api";

/** The runtime knobs (backend app/runtime.py): changed here, live within seconds. */
export default function SettingsPanel() {
  const [knobs, setKnobs] = useState<Knob[] | null>(null);
  const [draft, setDraft] = useState<Record<string, unknown>>({});
  const [status, setStatus] = useState<string | null>(null);

  useEffect(() => {
    api.admin.settings().then(setKnobs, (e: Error) => setStatus(e.message));
  }, []);

  async function save(changes: Record<string, unknown>) {
    try {
      setKnobs(await api.admin.changeSettings(changes));
      setDraft({});
      setStatus("Saved. Every server picks it up within a few seconds.");
    } catch (err) {
      setStatus((err as Error).message);
    }
  }

  if (!knobs) return <p className="muted">{status ?? "Loading…"}</p>;
  const groups = [...new Set(knobs.map((k) => k.group))];
  const changed = Object.keys(draft).length > 0;

  return (
    <section className="card">
      {groups.map((group) => (
        <fieldset key={group} className="admin-group">
          <legend>{group}</legend>
          {knobs
            .filter((k) => k.group === group)
            .map((knob) => (
              <div key={knob.name} className="admin-knob">
                <label htmlFor={`knob-${knob.name}`}>
                  <strong>{knob.label}</strong>
                  {knob.help && <span className="muted small"> {knob.help}</span>}
                </label>
                <KnobInput
                  knob={knob}
                  value={knob.name in draft ? draft[knob.name] : knob.value}
                  onChange={(value) => setDraft({ ...draft, [knob.name]: value })}
                />
                {knob.overridden && (
                  <button
                    type="button"
                    className="link small"
                    title={`.env value: ${String(knob.default)}`}
                    onClick={() => save({ [knob.name]: null })}
                  >
                    Reset to .env ({String(knob.default)})
                  </button>
                )}
              </div>
            ))}
        </fieldset>
      ))}
      <div className="actions">
        <button type="button" disabled={!changed} onClick={() => save(draft)}>
          Save changes
        </button>
        <button type="button" className="secondary" disabled={!changed} onClick={() => setDraft({})}>
          Discard
        </button>
      </div>
      {status && <p className="muted small">{status}</p>}
    </section>
  );
}

function KnobInput({
  knob,
  value,
  onChange,
}: {
  knob: Knob;
  value: unknown;
  onChange: (value: unknown) => void;
}) {
  const id = `knob-${knob.name}`;
  switch (knob.kind) {
    case "bool":
      return (
        <input id={id} type="checkbox" checked={Boolean(value)} onChange={(e) => onChange(e.target.checked)} />
      );
    case "choice":
      return (
        <select id={id} value={String(value)} onChange={(e) => onChange(e.target.value)}>
          {knob.choices.map((choice) => (
            <option key={choice}>{choice}</option>
          ))}
        </select>
      );
    case "int":
    case "float":
      return (
        <input
          id={id}
          type="number"
          step={knob.kind === "int" ? 1 : 0.01}
          value={String(value)}
          onChange={(e) => onChange(e.target.value === "" ? "" : Number(e.target.value))}
        />
      );
    default:
      return <input id={id} type="text" value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} />;
  }
}
