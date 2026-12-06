import { useState } from "react";
import { Link } from "react-router";

import { api, type AccountSettings, type AuditLevel, type Me } from "../api";
import { useAccount } from "../account";
import TwoStepSetup from "./TwoStepSetup";
import "../styles/account.css";

const THEMES: { value: AccountSettings["theme"]; title: string }[] = [
  { value: "system", title: "Match my device" },
  { value: "light", title: "Light" },
  { value: "dark", title: "Dark" },
];

// What the activity log may record about you (TECH_SPEC D27). Off by default.
const AUDIT_LEVELS: { value: AuditLevel; title: string; detail: string }[] = [
  {
    value: "off",
    title: "Off",
    detail: "Nothing about your learning is recorded for troubleshooting.",
  },
  {
    value: "standard",
    title: "Anonymous",
    detail:
      "What the app decided and why (which idea came next, scores), but nothing you typed. " +
      "Helps us fix problems without seeing your answers.",
  },
  {
    value: "full",
    title: "Full",
    detail:
      "Everything, including your answers and questions, so problems can be reproduced " +
      "exactly. Kept for a limited time.",
  },
];

/** Top right: sign in or create an account, or the signed-in learner's menu and settings.
 * `compact`: an icon, and only Log in, for the phone's lesson bar (the app's own top bar is
 * hidden there to give the conversation room). */
export default function AccountMenu({ compact = false }: { compact?: boolean }) {
  const account = useAccount();
  const [open, setOpen] = useState(false);
  const me = account.me;

  return (
    <div className="account-menu">
      {account.canSignIn && !me?.signed_in && (
        <>
          <button type="button" className="secondary" onClick={account.signIn}>
            Log in
          </button>
          {!compact && (
            <button type="button" onClick={() => account.signUp()}>
              Create account
            </button>
          )}
        </>
      )}
      {/* Settings are an account's; until then the corner theme switch is the only one. */}
      {me?.signed_in && (
        <button
          type="button"
          className="secondary"
          onClick={() => setOpen(!open)}
          aria-expanded={open}
          aria-label="Account settings"
          title="Account settings"
        >
          {!me.email_verified && <span className="dot-alert" aria-label="Email not confirmed" />}
          {compact ? "👤" : `${me.email ?? "Account"} ▾`}
        </button>
      )}
      {open && me?.signed_in && <AccountSettingsPanel me={me} onClose={() => setOpen(false)} />}
    </div>
  );
}

/** Only for a signed-in learner, so their settings are always saved ones. */
function AccountSettingsPanel({ me, onClose }: { me: Me; onClose: () => void }) {
  const account = useAccount();
  const theme = me.settings.theme;
  const audit = me.settings.audit_level;

  return (
    <div className="flyout card account-panel" role="dialog" aria-label="Account settings">
      {/* The way to your maps: a button like the menu's others, first (learner feedback). */}
      <Link className="button-link menu-courses" to="/courses" onClick={onClose}>
        📚 My courses
      </Link>
      {!me.email_verified && !me.locked && <ConfirmEmail />}
      <h2>Appearance</h2>
      <div className="mode-switch" role="radiogroup" aria-label="Theme">
        {THEMES.map((option) => (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={theme === option.value}
            className={theme === option.value ? "active" : ""}
            onClick={() => account.saveSettings({ theme: option.value })}
          >
            {option.title}
          </button>
        ))}
      </div>

      {/* Rarely changed, so folded away with the current choice showing (learner feedback).
          Not for a locked account: the API refuses it (TECH_SPEC D92). */}
      {!me.locked && (
        <details className="menu-section">
          <summary>
            <h2>Activity log</h2>
            <span className="muted small">
              {AUDIT_LEVELS.find((option) => option.value === audit)?.title}
            </span>
          </summary>
          <p className="muted small">
            What we may record to troubleshoot problems you run into. Applies to all your maps.
            Turning it down deletes what's been recorded so far.
          </p>
          <div className="mode-picker" role="radiogroup" aria-label="Activity log">
            {AUDIT_LEVELS.map((option) => (
              <label
                key={option.value}
                className={`mode ${audit === option.value ? "selected" : ""}`}
                title={option.detail}
              >
                <input
                  type="radio"
                  name="audit-level"
                  checked={audit === option.value}
                  onChange={() => account.saveSettings({ audit_level: option.value })}
                />
                <strong>{option.title}</strong>
                <span className="muted small">{option.detail}</span>
              </label>
            ))}
          </div>
        </details>
      )}
      {account.twoStep && !me.locked && <TwoStepSetup onlyWhileNeeded />}
      <p className="muted small">
        {me.maps} of {me.max_maps} maps used
      </p>
      <Link className="menu-account" to="/account" onClick={onClose}>
        Account and security
      </Link>
      <Link className="menu-account" to="/account?tab=terms" onClick={onClose}>
        Terms and privacy
      </Link>
      {me.dev_options && (
        <Link className="menu-account" to="/dev-settings" onClick={onClose}>
          Dev settings
        </Link>
      )}
      <div className="actions">
        {me.is_admin && (
          <Link className="button-link" to="/admin" onClick={onClose}>
            Admin dashboard
          </Link>
        )}
        <button type="button" className="secondary" onClick={account.signOut}>
          Log out
        </button>
        <button type="button" className="secondary" onClick={onClose}>
          Close
        </button>
      </div>
    </div>
  );
}

/** An email that isn't proven yet (TECH_SPEC D38): invites and admin rights wait on it. */
function ConfirmEmail() {
  const [status, setStatus] = useState<string | null>(null);
  return (
    <div className="note small">
      <p>
        <strong>Confirm your email.</strong> Invitations and some features need it.
      </p>
      {status ? (
        <p className="muted">{status}</p>
      ) : (
        <button
          type="button"
          className="secondary"
          onClick={() =>
            api.sendVerification().then(
              () => setStatus("Sent. Open the link in the email to confirm."),
              (err: Error) => setStatus(err.message),
            )
          }
        >
          Send me a link
        </button>
      )}
    </div>
  );
}
