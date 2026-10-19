import { type FormEvent, useEffect, useRef, useState } from "react";

import { api, type AdvisorMessage, type Concept } from "../../api";
import { useDraft } from "../../hooks/useDraft";
import { CitedText } from "../Citations";
import "../../styles/chat.css";

/**
 * The course advisor (TECH_SPEC D59): questions about the course as a whole, at the learner's
 * level. Its own conversation, kept with the course. Answers can point to ideas on the map;
 * clicking one goes there.
 */
export default function AdvisorPanel({
  curriculumId,
  concepts,
  onSelect,
}: {
  curriculumId: string;
  concepts: Concept[];
  onSelect: (concept: Concept) => void;
}) {
  const [messages, setMessages] = useState<AdvisorMessage[] | null>(null);
  const [draft, setDraft] = useDraft(`advisor:${curriculumId}`); // kept until sent (D66)
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const logRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api.advisor(curriculumId).then(setMessages, (e: Error) => setError(e.message));
  }, [curriculumId]);

  useEffect(() => {
    const log = logRef.current;
    if (log) log.scrollTop = log.scrollHeight;
  }, [messages, busy]);

  async function ask(event: FormEvent) {
    event.preventDefault();
    if (!draft.trim()) return;
    const question = draft;
    setDraft("");
    setBusy(true);
    setError(null);
    try {
      const added = await api.askAdvisor(curriculumId, question);
      setMessages((current) => [...(current ?? []), ...added]);
    } catch (err) {
      setDraft(question);
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function startOver() {
    await api.clearAdvisor(curriculumId).catch((e: Error) => setError(e.message));
    setMessages([]);
  }

  function go(key: string) {
    const concept = concepts.find((c) => c.key === key);
    if (concept) onSelect(concept);
  }

  return (
    <div className="chat advisor">
      <div className="chat-log" ref={logRef} aria-live="polite">
        {messages?.length === 0 && (
          <p className="muted small">
            Ask anything about this course: how its ideas fit together, what to learn next and
            why, or something well beyond where you are. Answers are pitched at your level.
          </p>
        )}
        {messages?.map((m, i) => (
          <div key={i} className={`bubble ${m.role === "learner" ? "learner" : "tutor"} ask`}>
            {m.role === "learner" ? m.text : <CitedText text={m.text} sources={m.sources} />}
            {m.concepts.length > 0 && (
              <div className="advisor-links">
                {m.concepts.map((c) => (
                  <button
                    key={c.key}
                    type="button"
                    className="link small"
                    onClick={() => go(c.key)}
                  >
                    📍 {c.title}
                  </button>
                ))}
              </div>
            )}
          </div>
        ))}
        {busy && <p className="muted small">Thinking…</p>}
      </div>
      <form className="chat-form" onSubmit={ask}>
        <textarea
          aria-label="Your question about the course"
          placeholder="Ask about the course… (Enter to send)"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              e.currentTarget.form?.requestSubmit();
            }
          }}
          disabled={busy}
          rows={2}
        />
        <div className="actions">
          {!!messages?.length && (
            <button type="button" className="secondary" onClick={() => void startOver()}>
              Start over
            </button>
          )}
          <button type="submit" disabled={busy || !draft.trim()}>
            Ask
          </button>
        </div>
      </form>
      {error && <p className="error small">{error}</p>}
    </div>
  );
}
