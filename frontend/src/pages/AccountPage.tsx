import { useEffect, useState } from "react";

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

