import { type FormEvent, type ReactNode, useEffect, useRef, useState } from "react";

import { api, type ChatMode, type Lesson, type Message, type ReplyResult } from "../api";
import { arrange } from "../lib/conversation";

interface LessonControls {
  onAdvance: () => void;
  onMoveOn: () => void;
  nextHint?: string; // where Next leads, e.g. "Emergency fund" (dev note #203)
  onPointAtNext?: (pointing: boolean) => void; // show on the map where Next leads
}

interface Props {
  lesson: Lesson;
  intro?: ReactNode; // lesson text shown above the messages, scrolling with them
  // Lessons get the Answer/Ask switch and the progress controls; quick checks are answer-only.
  controls?: LessonControls;
  onReply: (result: ReplyResult) => void;
}

const PLACEHOLDERS: Record<ChatMode, string> = {
  answer: "Answer the tutor's question in your own words… (Enter to send)",
  ask: "Ask the tutor anything about this lesson… (Enter to send)",
};

/** One scrolling conversation with the tutor, in two modes: answer the check, or ask. */
export default function LessonChat({ lesson, intro, controls, onReply }: Props) {
  const [mode, setMode] = useState<ChatMode>("answer");
  const [sending, setSending] = useState<Message | null>(null); // shown until the reply lands
  const messages = sending ? [...lesson.messages, sending] : lesson.messages;
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const logRef = useRef<HTMLDivElement>(null);
  const { shown, waiting } = arrange(messages);
  const latency = useAnswerLatency(
    waiting ? `${lesson.id}:${messages.indexOf(waiting)}` : null,
    mode === "answer" && !busy,
  );
  const inputRef = useRef<HTMLTextAreaElement>(null);

  // Give focus back to the box once the tutor has replied, so the learner can keep typing.
  useEffect(() => {
    if (!busy) inputRef.current?.focus();
  }, [busy]);

  useEffect(() => {
    const log = logRef.current;
    if (log) log.scrollTop = log.scrollHeight;
  }, [lesson.messages, sending, busy, mode]);

  async function send(event: FormEvent) {
    event.preventDefault();
    if (!draft.trim()) return;
    const text = draft;
    const latencyMs = mode === "answer" ? latency.take() : null;
    setSending({ role: "learner", text, mode });
    setDraft("");
    setBusy(true);
    setError(null);
    try {
      onReply(await api.reply(lesson.id, text, mode, latencyMs));
    } catch (err) {
      setDraft(text);
      setError((err as Error).message);
    } finally {
      setSending(null);
      setBusy(false);
    }
  }

  return (
    <div className="chat">
      <div className="chat-log" ref={logRef} aria-live="polite">
        {intro && <div className="chat-intro">{intro}</div>}
        {shown.map((m, i) => (
          <Bubble key={i} message={m} />
        ))}
        {waiting && mode === "answer" && <Bubble message={waiting} className="returning" />}
        {busy && <p className="bubble tutor typing">…</p>}
        {waiting && mode === "ask" && !busy && (
          <button
            type="button"
            className="waiting-question"
            onClick={() => setMode("answer")}
            title={waiting.text}
          >
            💬 The tutor's question is waiting. Answer it when you're ready
          </button>
        )}
      </div>

      {!lesson.finished && (
        <form onSubmit={send} className="chat-form">
          {controls && (
            <LessonBar lesson={lesson} mode={mode} onMode={setMode} controls={controls} />
          )}
          <textarea
            ref={inputRef}
            rows={3}
            value={draft}
            onChange={(e) => {
              latency.keystroke();
              setDraft(e.target.value);
            }}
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

/**
 * How long the learner took to start answering: from the question appearing to their first
 * keystroke, not counting time the page was hidden. A signal for the learning gauge (D26):
 * time to start is about thinking, while total time mostly reflects how much they wrote.
 */
function useAnswerLatency(questionKey: string | null, active: boolean) {
  const shownAt = useRef<number | null>(null);
  const hiddenMs = useRef(0);
  const hiddenSince = useRef<number | null>(null);
  const measured = useRef<number | null>(null);

  useEffect(() => {
    const now = performance.now();
    shownAt.current = questionKey && active ? now : null;
    hiddenMs.current = 0;
    hiddenSince.current = document.hidden ? now : null;
    measured.current = null;
  }, [questionKey, active]);

  useEffect(() => {
    const onVisibility = () => {
      const now = performance.now();
      if (document.hidden) hiddenSince.current = now;
      else if (hiddenSince.current !== null) {
        hiddenMs.current += now - hiddenSince.current;
        hiddenSince.current = null;
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => document.removeEventListener("visibilitychange", onVisibility);
  }, []);

  return {
    keystroke() {
      if (shownAt.current === null || measured.current !== null) return;
      measured.current = Math.round(performance.now() - shownAt.current - hiddenMs.current);
    },
    take(): number | null {
      const value = measured.current;
      shownAt.current = null;
      return value;
    },
  };
}

function Bubble({ message: m, className = "" }: { message: Message; className?: string }) {
  return (
    <p className={`bubble ${m.role} ${m.mode} ${className}`}>
      {m.mode === "ask" && (
        <span className="bubble-tag">{m.role === "learner" ? "Your question" : "Tutor"}</span>
      )}
      {m.text}
    </p>
  );
}

/** One outlined bar: understanding progress on top; mode switch and the way forward below. */
function LessonBar({
  lesson,
  mode,
  onMode,
  controls,
}: {
  lesson: Lesson;
  mode: ChatMode;
  onMode: (mode: ChatMode) => void;
  controls: LessonControls;
}) {
  const percent = Math.round(lesson.confidence * 100);
  const answered = lesson.messages.some((m) => m.role === "learner" && m.mode === "answer");
  return (
    <div className="lesson-bar">
      <div className="confidence-row">
        <span className="small">
          Your understanding: <strong>{percent}%</strong>
        </span>
        <span className="meter wide" aria-label={`Your understanding: ${percent}%`}>
          <span style={{ width: `${percent}%` }} />
        </span>
      </div>
      <div className="lesson-bar-row">
        <div className="mode-switch" role="tablist" aria-label="Chat mode">
          <button
            type="button"
            role="tab"
            aria-selected={mode === "answer"}
            className={mode === "answer" ? "active" : ""}
            onClick={() => onMode("answer")}
          >
            Answer
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "ask"}
            className={mode === "ask" ? "active" : ""}
            onClick={() => onMode("ask")}
          >
            Ask a question
          </button>
        </div>
        <span className="lesson-bar-spacer" />
        {lesson.can_move_on && answered && (
          <button
            type="button"
            className="link small"
            onClick={controls.onMoveOn}
            onMouseEnter={() => controls.onPointAtNext?.(true)}
            onMouseLeave={() => controls.onPointAtNext?.(false)}
            title={controls.nextHint && `Next: ${controls.nextHint}`}
          >
            Move on anyway
          </button>
        )}
        <button
          type="button"
          className="advance"
          onClick={controls.onAdvance}
          onMouseEnter={() => controls.onPointAtNext?.(true)}
          onMouseLeave={() => controls.onPointAtNext?.(false)}
          disabled={!lesson.can_advance}
          // Shades from grey to the accent color as confidence grows.
          style={{
            background: `color-mix(in srgb, var(--accent) ${percent}%, var(--node-locked))`,
          }}
          title={
            lesson.can_advance
              ? controls.nextHint
                ? `Next: ${controls.nextHint}`
                : "On to the next lesson"
              : `Unlocks at 100%${controls.nextHint ? `. Next: ${controls.nextHint}` : ""}`
          }
        >
          Next lesson →
        </button>
      </div>
    </div>
  );
}
