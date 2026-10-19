import { useEffect, useRef, useState } from "react";

import {
  type PersonalInfoAnswer,
  type PersonalInfoFound,
  setPersonalInfoAsker,
} from "../api";
import { audience, describe, withoutLabel } from "../lib/personalInfo";
import "../styles/personal-info.css";

const PREVIEW_CHARS = 400;

interface Asking {
  found: PersonalInfoFound;
  answer: (choice: PersonalInfoAnswer) => void;
}

/**
 * Asks before personal information goes out (TECH_SPEC D62). Mounted once; any request the
 * server sends back with what it found opens it (api.ts), and the learner's answer goes
 * back with the text: cancel, send without it, or send anyway. Escape cancels.
 */
export default function PersonalInfoDialog() {
  const [asking, setAsking] = useState<Asking | null>(null);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const withoutRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    setPersonalInfoAsker(
      (found) => new Promise((resolve) => setAsking({ found, answer: resolve })),
    );
    return () => setPersonalInfoAsker(() => Promise.resolve("cancel"));
  }, []);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!asking || !dialog) return;
    dialog.showModal();
    withoutRef.current?.focus(); // the useful, safe choice
  }, [asking]);

  function choose(choice: PersonalInfoAnswer) {
    asking?.answer(choice);
    setAsking(null);
    dialogRef.current?.close();
  }

  const found = asking?.found;
  const preview =
    found && found.redacted.length > PREVIEW_CHARS
      ? `${found.redacted.slice(0, PREVIEW_CHARS)}…`
      : found?.redacted;

  return (
    <dialog
      ref={dialogRef}
      className="card personal-info"
      aria-labelledby="personal-info-title"
      onCancel={(e) => {
        e.preventDefault(); // Escape: answered like Cancel, so the request doesn't hang
        choose("cancel");
      }}
    >
      {found && (
        <>
          <h2 id="personal-info-title">This looks like personal information</h2>
          <p>
            What you wrote seems to include {describe(found.kinds)}. {audience(found.where)}
          </p>
          <p className="muted small">Without it, we'd send:</p>
          <blockquote className="personal-info-preview">{preview}</blockquote>
          <div className="personal-info-actions">
            <button type="button" className="secondary" onClick={() => choose("cancel")}>
              Cancel
            </button>
            <button
              type="button"
              className="primary-choice"
              ref={withoutRef}
              onClick={() => choose("removed")}
            >
              {withoutLabel(found.kinds)}
            </button>
            <button type="button" className="secondary" onClick={() => choose("send")}>
              Send anyway
            </button>
          </div>
        </>
      )}
    </dialog>
  );
}
