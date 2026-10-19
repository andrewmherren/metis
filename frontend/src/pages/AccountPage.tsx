import { type FormEvent, useEffect, useState } from "react";

import { useAccount } from "../account";
import { api } from "../api";
import TwoStepSetup from "../components/TwoStepSetup";
import "../styles/account.css";

/** Account and security (TECH_SPEC D52): what's set up once and rarely changed, away from
 * the account menu. */
export default function AccountPage() {
  const account = useAccount();
  const me = account.me;

  if (!me) return <p className="muted">Loading…</p>;
  if (!me.signed_in) return <p className="muted">Sign in to see your account.</p>;

  return (
    <div className="account-page">
      <h1>Account and security</h1>
      <p className="muted">{me.email}</p>
      {account.twoStep && (
        <section className="card">
          <TwoStepSetup />
        </section>
      )}
      <SecurityLog />
      <YourData />
      <DeleteAccount email={me.email ?? ""} onDeleted={account.signOut} />
    </div>
  );
}

type SecurityEntry = Awaited<ReturnType<typeof api.securityLog>>[number];

/** Recent sign-ins and changes to the account, so anything that wasn't them stands out. */
function SecurityLog() {
  const [entries, setEntries] = useState<SecurityEntry[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.securityLog().then(setEntries, (err: Error) => setError(err.message));
  }, []);

  return (
    <section className="card">
      <h2>Recent activity</h2>
      <p className="muted small">
        Sign-ins and changes to your account. If something here wasn't you, change your password
        and set up two-step sign-in.
      </p>
      {error && <p className="error">{error}</p>}
      {entries && (
        <table className="security-log">
          <tbody>
            {entries.map((entry, i) => (
              <tr key={i}>
                <td className="muted small">{new Date(entry.occurred_at).toLocaleString()}</td>
                <td>{entry.description}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

/** Leaving: the account, its maps and progress, and its sign-in, all gone (TECH_SPEC D52). */
function DeleteAccount({ email, onDeleted }: { email: string; onDeleted: () => void }) {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function remove(event: FormEvent) {
    event.preventDefault();
    try {
      await api.deleteAccount(typed);
      onDeleted();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <section className="card">
      <h2>Delete your account</h2>
      <p className="muted small">
        Deletes your account, every map and all your progress, and your sign-in. It can't be
        undone.
      </p>
      {!open ? (
        <button type="button" className="secondary danger" onClick={() => setOpen(true)}>
          Delete my account…
        </button>
      ) : (
        <form onSubmit={remove}>
          <label className="small">
            Type <strong>{email}</strong> to confirm:{" "}
            <input
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
              autoComplete="off"
              aria-label="Your email, to confirm"
            />
          </label>
          <div className="actions">
            <button type="submit" className="danger-button" disabled={!typed.trim()}>
              Delete everything
            </button>
            <button type="button" className="secondary" onClick={() => setOpen(false)}>
              Keep my account
            </button>
          </div>
          {error && <p className="error">{error}</p>}
        </form>
      )}
    </section>
  );
}

/** Everything held about the account, as a file to keep or take elsewhere (TECH_SPEC D52). */
function YourData() {
  const [status, setStatus] = useState<string | null>(null);

  async function download() {
    try {
      const data = await api.exportMyData();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `my-data-${new Date().toISOString().slice(0, 10)}.json`;
      link.click();
      URL.revokeObjectURL(url);
      setStatus(null);
    } catch (err) {
      setStatus((err as Error).message);
    }
  }

  return (
    <section className="card">
      <h2>Your data</h2>
      <p className="muted small">
        Download everything we hold about your account: settings, maps, lessons and progress,
        notes you sent, your security and activity logs, and what your use of the AI cost.
      </p>
      <button type="button" className="secondary" onClick={() => void download()}>
        Download my data
      </button>
      {status && <p className="error">{status}</p>}
    </section>
  );
}

