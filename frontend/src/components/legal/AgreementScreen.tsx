import { type FormEvent, type ReactNode, useEffect, useState } from "react";
import { Link, useLocation } from "react-router";

import { useAccount } from "../../account";
import { api, ApiError, type DocumentRef } from "../../api";
import { andList, longDate } from "../../lib/wording";
import { ReaderLink } from "./DocumentReader";
import "../../styles/legal.css";

// Pages that stay open while an agreement is pending: reading the documents, the account's
// own page (download your data, delete the account), and finishing a sign-in. The API
// leaves the same things open (backend app/legal/agreements.py).
const OPEN_PATHS = ["/legal", "/account", "/auth/callback", "/verify-email"];

/** The app, or the agreement screen in its place while this learner has documents to agree
 * to (TECH_SPEC D67). A visitor has nothing to hold yet: they agree on the home page,
 * before their first map. */
export function AgreementGate({ children }: { children: ReactNode }) {
  const me = useAccount().me;
  const { pathname } = useLocation();
  const needed = me?.saved && me.may_use ? me.agreements_needed : [];
  const open = OPEN_PATHS.some((path) => pathname === path || pathname.startsWith(`${path}/`));
  if (needed.length === 0 || open) return children;
  return <AgreementScreen needed={needed} />;
}

/** The documents to agree to, with what can still be done without agreeing. */
function AgreementScreen({ needed }: { needed: DocumentRef[] }) {
  const account = useAccount();
  const [checked, setChecked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [agreedBefore, setAgreedBefore] = useState(false);
  const signedIn = account.me?.signed_in ?? false;

  useEffect(() => {
    // Agreed to an earlier version: this is an update, and it says so.
    api.myAgreements().then(
      (history) => setAgreedBefore(history.length > 0),
      () => setAgreedBefore(false),
    );
  }, []);

  async function agree(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.agree(Object.fromEntries(needed.map((doc) => [doc.kind, doc.version])));
      await account.refresh(); // the screen goes once nothing's needed
    } catch (err) {
      if (err instanceof ApiError && err.code === "agreement_out_of_date") {
        setChecked(false);
        await account.refresh(); // shows the newer version to read
      }
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="agreement card" aria-labelledby="agreement-title">
      <h1 id="agreement-title">
        {agreedBefore ? "We've updated our terms" : "Before you continue"}
      </h1>
      <p>
        {agreedBefore
          ? "Please read what changed and agree to keep using the app."
          : `Please read and agree to these to use ${import.meta.env.VITE_APP_NAME}.`}
      </p>
      <ul className="document-list">
        {needed.map((doc) => (
          <li key={doc.kind}>
            <ReaderLink kind={doc.kind} title={doc.title} />{" "}
            <span className="muted small">updated {longDate(doc.version)}</span>
          </li>
        ))}
      </ul>
      <form onSubmit={agree}>
        <label className="agree-check">
          <input
            type="checkbox"
            checked={checked}
            onChange={(e) => setChecked(e.target.checked)}
          />
          <span>
            I've read and agree to the {andList(needed.map((doc) => doc.title))}. I'm 18 or older and in the United
            States.
          </span>
        </label>
        <button type="submit" disabled={!checked || busy}>
          {busy ? "Saving…" : "Agree and continue"}
        </button>
        {error && <p className="error">{error}</p>}
      </form>
      <div className="meanwhile muted small">
        <p>
          Not ready to agree? You can't use the app until you do, but you can still read all
          our <Link to="/legal">terms and policies</Link>
          {signedIn ? (
            <>
              , download your data or delete your account in{" "}
              <Link to="/account?tab=data">Account and security</Link>, or log out.
            </>
          ) : (
            "."
          )}
        </p>
        {signedIn && (
          <button type="button" className="secondary" onClick={account.signOut}>
            Log out
          </button>
        )}
      </div>
    </section>
  );
}
