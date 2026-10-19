import { type FormEvent, useEffect, useRef, useState } from "react";

import { api, type Assessment } from "../api";
import { useDraft } from "../hooks/useDraft";
import Thinking from "./Thinking";

interface Props {
  curriculumId: string;
  onDone: () => void; // start (or continue) learning from the new placement
  onCancel: () => void;
}

/**
 * A brief placement conversation, like talking with an academic advisor: a few open
 * questions, then the tutor places you on the map (TECH_SPEC D22).
 */
export default function AssessmentPanel({ curriculumId, onDone, onCancel }: Props) {
  const [assessment, setAssessment] = useState<Assessment | null>(null);
  // Kept until sent (D66); nothing until the assessment it belongs to has loaded.
  const [draft, setDraft] = useDraft(assessment ? `assessment:${assessment.id}` : null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const logRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  // Give focus back to the box once the tutor has replied, so the learner can keep typing.
  useEffect(() => {
    if (!busy) inputRef.current?.focus();
  }, [busy]);
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return; // StrictMode runs effects twice in development
    started.current = true;
    api
      .startAssessment(curriculumId)
      .then(setAssessment)
      .catch((err: Error) => setError(err.message))
      .finally(() => setBusy(false));
  }, [curriculumId]);

  useEffect(() => {
    const log = logRef.current;
    if (log) log.scrollTop = log.scrollHeight;
  }, [assessment, busy]);

  async function act(action: () => Promise<Assessment>) {
    setBusy(true);
    setError(null);
    try {
      setAssessment(await action());
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function send(event: FormEvent) {
    event.preventDefault();
    if (!assessment || !draft.trim()) return;
    const text = draft;
    const before = assessment;
    setDraft("");
    setAssessment({
      ...assessment,
      messages: [...assessment.messages, { role: "learner", text, mode: "answer" }],
    });
    act(() =>
      api.replyAssessment(assessment.id, text).catch((err: unknown) => {
        // Not sent (D62), or it may not have arrived (D66): back to their draft.
        setDraft(text);
        setAssessment(before);
        throw err;
      }),
    );
  }

  return (
    <article className="card lesson">
      <p className="eyebrow">Brief assessment</p>
      <h1>Let's see where you are</h1>
      <p className="muted small">
        A short conversation, not a test. Tell the tutor what you know in your own words; it's
        looking at the ideas and language you use to decide where you should start. You can
        always change direction later.
      </p>

      <div className="chat">
        <div className="chat-log" ref={logRef} aria-live="polite">
          {assessment?.messages.map((m, i) => (
            <p key={i} className={`bubble ${m.role}`}>
              {m.text}
            </p>
          ))}
          {busy && <Thinking />}
        </div>

        {assessment && !assessment.finished && (
          <form onSubmit={send} className="chat-form">
            <textarea
              ref={inputRef}
              rows={3}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  e.currentTarget.form?.requestSubmit();
                }
              }}
              placeholder="Answer in your own words… (Enter to send)"
              disabled={busy}
              aria-label="Your answer"
            />
            <div className="actions">
              <button type="submit" disabled={busy || !draft.trim()}>
                Send
              </button>
              <button
                type="button"
                className="secondary"
                disabled={busy}
                onClick={() => act(() => api.finishAssessment(assessment.id))}
              >
                Finish now
              </button>
              <button type="button" className="link" onClick={onCancel}>
                Not now
              </button>
              <span className="muted small">
                Up to {assessment.questions_left} more question
                {assessment.questions_left === 1 ? "" : "s"}
              </span>
            </div>
          </form>
        )}
      </div>

      {assessment?.finished && (
        <div className="feedback good">
          <p>
            <strong>{assessment.level}</strong>
            {assessment.placed.length > 0
              ? ` · ${assessment.placed.length} ideas marked as skipped ahead (we'll double-check them along the way).`
              : " · We'll start from the beginning."}
          </p>
          <button onClick={onDone}>Start learning</button>
        </div>
      )}
      {error && <p className="error">{error}</p>}
    </article>
  );
}
