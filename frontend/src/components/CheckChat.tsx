import { type FormEvent, useState } from "react";

import { api, type Lesson, type ReplyResult } from "../api";

interface Props {
  lesson: Lesson;
  onFinished: (result: ReplyResult) => void;
}

/** The knowledge check as a short conversation with the tutor. */
export default function CheckChat({ lesson, onFinished }: Props) {
  const [messages, setMessages] = useState(lesson.messages);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [finished, setFinished] = useState(lesson.finished);

  async function send(event: FormEvent) {
    event.preventDefault();
    if (!draft.trim()) return;
    const text = draft;
    setMessages([...messages, { role: "learner", text }]);
    setDraft("");
    setBusy(true);
    setError(null);
    try {
      const result = await api.reply(lesson.id, text);
      setMessages(result.lesson.messages);
      if (result.done) {
        setFinished(true);
        onFinished(result);
      }
    } catch (err) {
      setMessages(messages);
      setDraft(text);
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="chat">
      {messages.map((m, i) => (
        <p key={i} className={`bubble ${m.role}`}>
          {m.text}
        </p>
      ))}
      {busy && <p className="bubble tutor typing">…</p>}
      {!finished && (
        <form onSubmit={send} className="chat-form">
          <textarea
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
          <button type="submit" disabled={busy || !draft.trim()}>
            Send
          </button>
        </form>
      )}
      {error && <p className="error">{error}</p>}
    </div>
  );
}
