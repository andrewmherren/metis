import { type FormEvent, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";

import { useAccount } from "../account";
import { type Agreed, api, type LegalSummary, type MyInvite } from "../api";
import TwoStepSetup from "../components/TwoStepSetup";
import type { PasswordChange } from "../lib/password";
import { longDate } from "../lib/wording";
import "../styles/account.css";

// In tabs, so the long activity log doesn't push everything else down (feedback). The tab
// is in the address, so the account menu and the agreement screen can link to one.
const TABS = {
  security: "Sign-in",
  activity: "Recent activity",
  invites: "Invites",
  terms: "Terms and privacy",
  data: "Your data",
} as const;
type Tab = keyof typeof TABS;

/** Account and security (TECH_SPEC D52): what's set up once and rarely changed, away from
 * the account menu. */
export default function AccountPage() {
  const account = useAccount();
  const me = account.me;
  const [params, setParams] = useSearchParams();

  if (!me) return <p className="muted">Loading…</p>;
  if (!me.signed_in) return <p className="muted">Sign in to see your account.</p>;

  const tabs = (Object.keys(TABS) as Tab[]).filter(
    (key) => key !== "invites" || me.features.includes("invites"),
  );
  const asked = params.get("tab") as Tab | null;
  const tab = asked && tabs.includes(asked) ? asked : "security";

  return (
    <div className="account-page">
      <h1>Account and security</h1>
      <p className="muted">{me.email}</p>
      {/* Locked (TECH_SPEC D92): only the password, the activity, the terms and the data. */}
      {me.locked && (
        <p className="card error">
          Your account is locked. You can still change your password, see its activity and the
          terms, and download or delete your data.
          {me.contact_email && ` If you think that's a mistake, email ${me.contact_email}.`}
        </p>
      )}
      <div className="mode-switch account-tabs" role="tablist" aria-label="Account sections">
        {tabs.map((key) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            className={tab === key ? "active" : ""}
            onClick={() => setParams({ tab: key }, { replace: true })}
          >
            {TABS[key]}
          </button>
        ))}
      </div>
      <div role="tabpanel" aria-label={TABS[tab]}>
        {tab === "security" && (
          <>
            {account.password && <Password how={account.password} />}
            {account.twoStep && !me.locked && (
              <section className="card">
                <TwoStepSetup />
              </section>
            )}
            {!account.password && !account.twoStep && (
              <p className="card muted">Your sign-in is managed by your sign-in provider.</p>
            )}
          </>
        )}
        {tab === "activity" && <SecurityLog />}
        {tab === "invites" && <InviteSomeone />}
        {tab === "terms" && <TermsAgreed />}
        {tab === "data" && (
          <>
            <YourData />
            <DeleteAccount email={me.email ?? ""} onDeleted={account.signOut} />
          </>
        )}
      </div>
    </div>
  );
}

/** The documents in force and what this learner agreed to, when (TECH_SPEC D67). */
function TermsAgreed() {
  const [documents, setDocuments] = useState<LegalSummary[] | null>(null);
  const [history, setHistory] = useState<Agreed[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.legal().then(setDocuments, (err: Error) => setError(err.message));
    api.myAgreements().then(setHistory, (err: Error) => setError(err.message));
  }, []);

  return (
    <section className="card">
      <h2>Terms and privacy</h2>
      {error && <p className="error">{error}</p>}
      {documents && (
        <table className="security-log">
          <tbody>
            {documents.map((doc) => {
              const agreed = history?.find((a) => a.document === doc.kind);
              return (
                <tr key={doc.kind}>
                  <td>
                    <Link to={`/legal/${doc.kind}`}>{doc.title}</Link>
                    <div className="muted small">updated {longDate(doc.version)}</div>
                  </td>
                  <td className="muted small">
                    {!doc.requires_agreement
                      ? "Part of the terms and privacy policy"
                      : agreed
                        ? `You agreed to the version of ${longDate(agreed.version)} on ` +
                          new Date(agreed.agreed_at).toLocaleDateString()
                        : "Not agreed to yet"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      {history && history.length > 1 && (
        <details className="menu-section">
          <summary>
            <h3>Everything you've agreed to</h3>
          </summary>
          <table className="security-log">
            <tbody>
              {history.map((a, i) => (
                <tr key={i}>
                  <td className="muted small">{new Date(a.agreed_at).toLocaleString()}</td>
                  <td>
                    {documents?.find((d) => d.kind === a.document)?.title ?? a.document}, version
                    of {longDate(a.version)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
      <p className="muted small">
        Earlier versions are kept, so the exact text you agreed to can always be found. Ask
        us if you need it.
      </p>
    </section>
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

/** Changed at the sign-in provider: from here with Cognito, on Keycloak's own pages. */
function Password({ how }: { how: PasswordChange }) {
  const [current, setCurrent] = useState("");
  const [proposed, setProposed] = useState("");
  const [repeated, setRepeated] = useState("");
  const [status, setStatus] = useState<string | null>(null);

  async function change(event: FormEvent) {
    event.preventDefault();
    if (how.kind !== "here") return;
    if (proposed !== repeated) {
      setStatus("The new passwords don't match.");
      return;
    }
    try {
      await how.change(current, proposed);
      setCurrent("");
      setProposed("");
      setRepeated("");
      setStatus("Password changed.");
    } catch (err) {
      setStatus((err as Error).message);
    }
  }

  return (
    <section className="card">
      <h2>Password</h2>
      {how.kind === "provider" ? (
        <a href={how.url}>Change your password</a>
      ) : (
        <form className="password-form" onSubmit={change}>
          <label>
            Current password
            <input
              type="password"
              autoComplete="current-password"
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
              required
            />
          </label>
          <label>
            New password <span className="muted small">(at least 10 characters)</span>
            <input
              type="password"
              autoComplete="new-password"
              minLength={10}
              value={proposed}
              onChange={(e) => setProposed(e.target.value)}
              required
            />
          </label>
          <label>
            New password again
            <input
              type="password"
              autoComplete="new-password"
              value={repeated}
              onChange={(e) => setRepeated(e.target.value)}
              required
            />
          </label>
          <div className="actions">
            <button type="submit">Change password</button>
          </div>
          {status && <p className="muted small">{status}</p>}
        </form>
      )}
    </section>
  );
}

/** Inviting people, for those the invites feature is on for (TECH_SPEC D56). */
function InviteSomeone() {
  const [invites, setInvites] = useState<MyInvite[]>([]);
  const [email, setEmail] = useState("");
  const [status, setStatus] = useState<string | null>(null);

  const load = () => api.myInvites().then(setInvites, (e: Error) => setStatus(e.message));
  useEffect(() => {
    void load();
  }, []);

  async function invite(event: FormEvent) {
    event.preventDefault();
    try {
      const sent = await api.inviteSomeone(email);
      setStatus(
        sent.send_failed
          ? `Invited ${sent.email}, but the email couldn't be sent. Tell them to sign up with that address.`
          : `Invited ${sent.email}. They'll get an email with a link.`,
      );
      setEmail("");
      await load();
    } catch (err) {
      setStatus((err as Error).message);
    }
  }

  async function withdraw(address: string) {
    await api.withdrawInvite(address).catch((e: Error) => setStatus(e.message));
    await load();
  }

  return (
    <section className="card">
      <h2>Invite someone</h2>
      {/* The invite says who it's from (TECH_SPEC D74); the privacy policy says so too. */}
      <p className="muted small">The invite tells them it's from you, with your email address.</p>
      <form className="admin-toolbar" onSubmit={invite}>
        <input
          type="email"
          aria-label="Email to invite"
          placeholder="friend@example.com"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
        />
        <button type="submit">Send invite</button>
      </form>
      {status && <p className="muted small">{status}</p>}
      {invites.length > 0 && (
        <table className="security-log">
          <tbody>
            {invites.map((invite) => (
              <tr key={invite.email}>
                <td>{invite.email}</td>
                <td className="muted small">
                  until {new Date(invite.expires_at).toLocaleDateString()}
                </td>
                <td>
                  <button
                    type="button"
                    className="link small"
                    onClick={() => void withdraw(invite.email)}
                  >
                    Withdraw
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

