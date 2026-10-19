import { QRCodeSVG } from "qrcode.react";
import { type FormEvent, useEffect, useState } from "react";

import { useAccount } from "../account";
import { api, type TwoStepStart } from "../api";

/** Two-step sign-in: an authenticator app's code at every sign-in (review S18). Admin tools
 * need it, in a session that signed in with a code (TECH_SPEC D48): setting it up ends every
 * session, this one too. The sign-in pages can ask for a code but can't set one up, so it's
 * set up here. The account menu shows it only while it needs doing (`onlyWhileNeeded`); the
 * Account page always does. */
export default function TwoStepSetup({ onlyWhileNeeded = false }: { onlyWhileNeeded?: boolean }) {
  const { signOut } = useAccount();
  const [enrolled, setEnrolled] = useState<boolean | null>(null);
  const [signInAgain, setSignInAgain] = useState(false);
  const [setup, setSetup] = useState<TwoStepStart | null>(null);
  const [code, setCode] = useState("");
  const [status, setStatus] = useState<string | null>(null);

  useEffect(() => {
    api.twoStep().then(
      (s) => {
        setEnrolled(s.enrolled);
        setSignInAgain(s.sign_in_again ?? false);
      },
      () => setEnrolled(null),
    );
  }, []);

  async function start() {
    try {
      setSetup(await api.startTwoStep());
      setStatus(null);
    } catch (err) {
      setStatus((err as Error).message);
    }
  }

  async function confirm(event: FormEvent) {
    event.preventDefault();
    try {
      await api.confirmTwoStep(code);
      setEnrolled(true);
      setSignInAgain(true);
      setSetup(null);
      setStatus("Done. Sign in again now: from here on, signing in asks for a code from the app.");
    } catch (err) {
      setStatus((err as Error).message);
    }
  }

  if (enrolled === null) return null;
  if (onlyWhileNeeded && enrolled && !signInAgain && !setup && !status) return null;
  return (
    <section className="two-step">
      <h2>Two-step sign-in</h2>
      {enrolled && !setup && <p className="small">On: signing in asks for a code from your app.</p>}
      {enrolled && !setup && !signInAgain && !onlyWhileNeeded && (
        <button type="button" className="secondary" onClick={start}>
          Use a new authenticator
        </button>
      )}
      {enrolled && signInAgain && (
        <button type="button" className="secondary" onClick={signOut}>
          Sign out to sign in with a code
        </button>
      )}
      {!enrolled && !setup && (
        <>
          <p className="muted small">
            Ask for a code from an authenticator app (Google Authenticator, 1Password, …) each time
            you sign in. Admin tools need it.
          </p>
          <button type="button" className="secondary" onClick={start}>
            Set up
          </button>
        </>
      )}
      {setup && (
        <form onSubmit={confirm}>
          <ol className="small">
            <li>
              Scan this with your authenticator app:
              {/* Drawn here, from the setup link: the secret goes to no other site. Dark on
                  light in either theme, which is what scanners read best. */}
              <QRCodeSVG
                className="two-step-qr"
                value={setup.uri}
                size={176}
                marginSize={2}
                bgColor="#ffffff"
                fgColor="#000000"
                title="Two-step sign-in setup code"
              />
              Or <a href={setup.uri}>open it on this phone</a>, or enter this key:
              <code className="two-step-secret">{setup.secret}</code>
            </li>
            <li>Enter the 6-digit code it shows:</li>
          </ol>
          <div className="admin-toolbar">
            <input
              aria-label="Code from the app"
              inputMode="numeric"
              autoComplete="one-time-code"
              pattern="[0-9]{6}"
              maxLength={6}
              value={code}
              onChange={(e) => setCode(e.target.value.trim())}
              required
            />
            <button type="submit">Turn on</button>
          </div>
        </form>
      )}
      {status && <p className="muted small">{status}</p>}
    </section>
  );
}
