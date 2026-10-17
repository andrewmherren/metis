import { type FormEvent, useEffect, useRef, useState } from "react";

import { api, type ChatMode, type Lesson, type ReplyResult } from "../api";

interface Props {
  lesson: Lesson;
  allowAsk: boolean; // lessons allow questions; quick checks are answer-only
  onReply: (result: ReplyResult) => void;
}

const PLACEHOLDERS: Record<ChatMode, string> = {
  answer: "Answer the tutor's question in your own words… (Enter to send)",
  ask: "Ask the tutor anything about this lesson… (Enter to send)",
};

/** One scrolling conversation with the tutor, in two modes: answer the check, or ask. */
export default function LessonChat({ lesson, allowAsk, onReply }: Props) {
  const [mode, setMode] = useState<ChatMode>("answer");
  const [messages, setMessages] = useState(lesson.messages);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const logRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  // Give focus back to the box once the tutor has replied, so the learner can keep typing.
  useEffect(() => {
    if (!busy) inputRef.current?.focus();
  }, [busy]);

  useEffect(() => setMessages(lesson.messages), [lesson.messages]);

  useEffect(() => {
    const log = logRef.current;
    if (log) log.scrollTop = log.scrollHeight;
  }, [messages, busy]);

  async function send(event: FormEvent) {
    event.preventDefault();
    if (!draft.trim()) return;
    const text = draft;
    setMessages([...messages, { role: "learner", text, mode }]);
    setDraft("");
    setBusy(true);
    setError(null);
    try {
      onReply(await api.reply(lesson.id, text, mode));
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
      <div className="chat-log" ref={logRef} aria-live="polite">
        {messages.map((m, i) => (
          <p key={i} className={`bubble ${m.role} ${m.mode}`}>
            {m.mode === "ask" && <span className="bubble-tag">{m.role === "learner" ? "Your question" : "Tutor"}</span>}
            {m.text}
          </p>
        ))}
        {busy && <p className="bubble tutor typing">…</p>}
      </div>

      {!lesson.finished && (
        <form onSubmit={send} className="chat-form">
          {allowAsk && (
            <div className="mode-switch" role="tablist" aria-label="Chat mode">
              <button
                type="button"
                role="tab"
                aria-selected={mode === "answer"}
                className={mode === "answer" ? "active" : ""}
                onClick={() => setMode("answer")}
              >
                Answer
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mode === "ask"}
                className={mode === "ask" ? "active" : ""}
                onClick={() => setMode("ask")}
              >
                Ask a question
              </button>
            </div>
          )}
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
            placeholder={PLACEHOLDERS[mode]}
            disabled={busy}
            aria-label={mode === "answer" ? "Your answer" : "Your question"}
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
