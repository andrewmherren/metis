import { type FormEvent, useEffect, useState } from "react";
import { useLocation } from "react-router";

import { useAccount } from "../account";
import { api } from "../api";
import { devContext } from "../devContext";
import "../styles/feedback.css";

type ContextLevel = "none" | "anonymous" | "full";

// How much context comes with the note (TECH_SPEC D29). Hover explains each one.
const LEVELS: { value: ContextLevel; title: string; detail: string }[] = [
  {
    value: "none",
    title: "None",
    detail: "Just your note and which screen you sent it from. Nothing else about what you were doing.",
  },
  {
    value: "anonymous",
    title: "Anonymous",
    detail:
      "Your note plus what was on screen and where you were in your map, without anything " +
      "you typed and without who you are.",
  },
  {
    value: "full",
    title: "Full",
    detail:
      "Your note plus everything about the moment, including your recent answers and your " +
      "account, so we can reproduce it exactly and follow up.",
  },
];

// Opens the form from elsewhere: on a phone the corner button is hidden in the learn view,
// where it would cover Send, and the course drawer offers it instead.
const OPEN_EVENT = "open-feedback";

function useCanSendFeedback(): boolean {
  const account = useAccount();
  // Accounts only, when accounts exist (TECH_SPEC D40); without sign-in, anyone.
  return !(account.canSignIn && !account.me?.signed_in);
}

/** An icon button that opens the feedback form, for where the corner button is hidden;
 * nothing when feedback isn't available. */
export function FeedbackLink() {
  if (!useCanSendFeedback()) return null;
  return (
    <button
      type="button"
      className="secondary icon"
      onClick={() => window.dispatchEvent(new Event(OPEN_EVENT))}
      aria-label="Feedback"
      title="Tell us what went well or could be better"
    >
      💬
    </button>
  );
}

/** Signed-in learners can tell us what went well or could be better, from any page. */
export default function FeedbackButton() {
  const location = useLocation();
  const account = useAccount();
  const canSend = useCanSendFeedback();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [level, setLevel] = useState<ContextLevel>("anonymous");
  const [status, setStatus] = useState<string | null>(null);

  // Suggest what the learner already allows, and at least Anonymous: enough context to look
  // into a problem (learner feedback). They can still pick less.
  const suggestedLevel: ContextLevel =
    account.me?.settings.audit_level === "full" ? "full" : "anonymous";

  useEffect(() => {
    function openForm() {
      setLevel(suggestedLevel);
      setOpen(true);
    }
    window.addEventListener(OPEN_EVENT, openForm);
    return () => window.removeEventListener(OPEN_EVENT, openForm);
  }, [suggestedLevel]);

  async function send(event: FormEvent) {
    event.preventDefault();
    const context = devContext();
    // The page decides which map the note is about; stale context from a previous page is
    // only used if it belongs to the same map.
    const pathId = location.pathname.match(/^\/learn\/([0-9a-f-]{36})/)?.[1] ?? null;
    const sameMap = pathId !== null && context.curriculumId === pathId;
    try {
      // At None only the note and the page go; the server drops the ids below Full.
      const withContext = level !== "none";
      await api.sendFeedback({
        text,
        page: location.pathname,
        context_level: level,
        curriculum_id: withContext ? pathId : null,
        lesson_id: withContext && sameMap ? (context.lessonId ?? null) : null,
        client: withContext
          ? { ...context, viewport: `${window.innerWidth}x${window.innerHeight}` }
          : {},
      });
      setText("");
      setOpen(false);
      setStatus("Thanks! We read every note.");
    } catch (err) {
      setStatus((err as Error).message);
    }
    setTimeout(() => setStatus(null), 4000);
  }

  if (!canSend) return null;

  return (
    <div className="feedback-widget">
      {open && (
        <form className="card feedback-panel" onSubmit={send}>
          <label htmlFor="feedback-text">Tell us what we did well or could improve</label>
          <textarea
            id="feedback-text"
            rows={4}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="e.g. the lesson on interest rates finally made it click"
            autoFocus
          />
          <span className="small muted">Send with it:</span>
          <div className="mode-switch" role="radiogroup" aria-label="Context to send">
            {LEVELS.map((option) => (
              <button
                key={option.value}
                type="button"
                role="radio"
                aria-checked={level === option.value}
                className={level === option.value ? "active" : ""}
                onClick={() => setLevel(option.value)}
                title={option.detail}
              >
                {option.title}
              </button>
            ))}
          </div>
          <span className="small muted">{LEVELS.find((o) => o.value === level)?.detail}</span>
          <div className="actions">
            <button type="submit" disabled={!text.trim()}>
              Send
            </button>
            <button type="button" className="secondary" onClick={() => setOpen(false)}>
              Cancel
            </button>
          </div>
        </form>
      )}
      {status && <p className="feedback-status">{status}</p>}
      <button
        className="feedback-toggle"
        onClick={() => {
          if (!open) setLevel(suggestedLevel);
          setOpen(!open);
        }}
        aria-expanded={open}
      >
        💬 Feedback
      </button>
    </div>
  );
}
