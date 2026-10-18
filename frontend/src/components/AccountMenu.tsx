import { useState } from "react";

import { type AuditLevel, type AccountSettings } from "../api";
import { useAccount } from "../account";
import { themeChoice } from "../theme";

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

/** Top right: sign in or create an account, or the signed-in learner's menu and settings. */
export default function AccountMenu() {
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
          <button type="button" onClick={account.signUp}>
            Create account
          </button>
        </>
      )}
      <button
        type="button"
        className="secondary"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        aria-label="Account settings"
        title="Account settings"
      >
        {me?.signed_in ? `${me.email ?? "Account"} ▾` : "⚙"}
      </button>
      {open && <AccountSettingsPanel onClose={() => setOpen(false)} />}
    </div>
  );
}

function AccountSettingsPanel({ onClose }: { onClose: () => void }) {
  const account = useAccount();
  const me = account.me;
  const theme = me?.saved ? me.settings.theme : themeChoice();
  const audit = me?.settings.audit_level ?? "off";

  return (
    <div className="flyout card account-panel" role="dialog" aria-label="Account settings">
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

      <h2>Activity log</h2>
      <p className="muted small">
        What we may record to troubleshoot problems you run into. Applies to all your maps.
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
              disabled={!me?.saved}
              onChange={() => account.saveSettings({ audit_level: option.value })}
            />
            <strong>{option.title}</strong>
            <span className="muted small">{option.detail}</span>
          </label>
        ))}
      </div>
      {!me?.saved && <p className="muted small">Available once you've started a map.</p>}

      {me && (
        <p className="muted small">
          {me.maps} of {me.max_maps} maps used
          {!me.signed_in && account.canSignIn && " · create a free account for more"}
        </p>
      )}
      <div className="actions">
        {me?.signed_in && (
          <button type="button" className="secondary" onClick={account.signOut}>
            Log out
          </button>
        )}
        <button type="button" className="secondary" onClick={onClose}>
          Close
        </button>
      </div>
    </div>
  );
}
