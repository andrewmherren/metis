import { type FormEvent, useEffect, useState } from "react";

import { api, type ModelKey } from "../../api";

const SOURCES: Record<string, string> = {
  dashboard: "Saved here",
  env: "From .env",
  none: "Not set",
};

/** The model providers' API keys (TECH_SPEC D42): write-only, stored encrypted. Which
 * provider is in use is under Settings > Models. */
export default function ModelKeysPanel() {
  const [keys, setKeys] = useState<ModelKey[] | null>(null);
  const [status, setStatus] = useState<string | null>(null);

  useEffect(() => {
    api.admin.secrets().then(setKeys, (e: Error) => setStatus(e.message));
  }, []);

  async function change(run: () => Promise<ModelKey[]>, done: string) {
    try {
      setKeys(await run());
      setStatus(done);
    } catch (err) {
      setStatus((err as Error).message);
    }
  }

  if (!keys) return <p className="muted">{status ?? "Loading…"}</p>;
  return (
    <section className="card">
      <p className="muted small">
        A key saved here replaces the one in <code>.env</code>. It's stored encrypted and never
        shown again: only its last four characters, so you can tell which one it is.
      </p>
      {keys.map((key) => (
        <KeyForm
          key={key.name}
          secret={key}
          onSave={(value) =>
            change(() => api.admin.setSecret(key.name, value), `Saved the ${key.label}.`)
          }
          onRemove={() =>
            change(() => api.admin.removeSecret(key.name), `Removed the ${key.label}.`)
          }
        />
      ))}
      {status && <p className="muted small">{status}</p>}
    </section>
  );
}

function KeyForm({
  secret,
  onSave,
  onRemove,
}: {
  secret: ModelKey;
  onSave: (value: string) => Promise<void>;
  onRemove: () => Promise<void>;
}) {
  const [value, setValue] = useState("");
  const id = `secret-${secret.name}`;

  async function submit(event: FormEvent) {
    event.preventDefault();
    await onSave(value);
    setValue("");
  }

  return (
    <form className="admin-group admin-key" onSubmit={submit}>
      <label htmlFor={id}>
        <strong>{secret.label}</strong> <span className="muted small">{secret.help}</span>
      </label>
      <p className="small">
        {SOURCES[secret.source] ?? secret.source}
        {secret.source === "dashboard" && secret.hint && ` (${secret.hint})`}
        {!secret.readable && (
          <span className="error">
            {" "}
            The saved key can't be read: SECRETS_KEY changed. Enter it again.
          </span>
        )}
      </p>
      <div className="admin-toolbar">
        <input
          id={id}
          type="password"
          autoComplete="off"
          spellCheck={false}
          placeholder={secret.source === "none" ? "Paste the key" : "Paste a new key to replace it"}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          required
        />
        <button type="submit">Save</button>
        {secret.hint && (
          <button type="button" className="link small" onClick={() => void onRemove()}>
            Remove
          </button>
        )}
      </div>
    </form>
  );
}
