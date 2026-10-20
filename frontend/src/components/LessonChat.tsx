import { type FormEvent, Fragment, type ReactNode, useEffect, useRef, useState } from "react";

import {
  ApiError,
  api,
  type ChatMode,
  type Lesson,
  MAYBE_SENT,
  type Message,
  type ReplyResult,
} from "../api";
import { arrange } from "../lib/conversation";
import { useDraft } from "../hooks/useDraft";
import { CitedText } from "./Citations";
import "../styles/chat.css";
import Thinking from "./Thinking";

interface LessonControls {
  onAdvance: () => void;
  onMoveOn: () => void;
  nextHint?: string; // where Next leads, e.g. "Emergency fund" (TECH_SPEC D25)
  onPointAtNext?: (pointing: boolean) => void; // show on the map where Next leads
}

interface Props {
  lesson: Lesson;
  intro?: ReactNode; // lesson text shown above the messages, scrolling with them
  // Lessons get the progress controls; quick checks only the Answer/Ask switch.
  controls?: LessonControls;
  // A finished lesson the learner came back to: questions only, no check (TECH_SPEC D34).
  askOnly?: boolean;
  onReply: (result: ReplyResult) => void;
  onRecheck?: () => void; // reload the lesson from the server
}

const PLACEHOLDERS: Record<ChatMode, string> = {
  answer: "Answer the tutor's question in your own words… (Enter to send)",
  ask: "Ask the tutor anything about this lesson… (Enter to send)",
};

/** One scrolling conversation with the tutor, in two modes: answer the check, or ask. */
export default function LessonChat({
  lesson,
  intro,
  controls,
  askOnly,
  onReply,
  onRecheck,
}: Props) {
  const [chosenMode, setMode] = useState<ChatMode>(askOnly ? "ask" : "answer");
  // Passed at 100%: no question is waiting until the learner asks for more (TECH_SPEC D34).
  const choosing = !!controls && !lesson.finished && !lesson.question_open;
  const mode: ChatMode = askOnly || choosing ? "ask" : chosenMode;
  const [sending, setSending] = useState<Message | null>(null); // shown until the reply lands
  const messages = sending ? [...lesson.messages, sending] : lesson.messages;
  const [draft, setDraft] = useDraft(`lesson:${lesson.id}`); // kept until sent (D66)

  // A draft that's exactly the last thing sent did arrive: the connection dropped after
  // sending it, and the lesson was reloaded to check (D66).
  const lastSent = [...lesson.messages].reverse().find((m) => m.role === "learner")?.text;
  useEffect(() => {
    if (lastSent && draft && draft === lastSent) setDraft("");
    // Only when the conversation changes, not on every keystroke.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lastSent]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const logRef = useRef<HTMLDivElement>(null);
  const { shown, waiting } = arrange(messages, lesson.question_open);
  const latency = useAnswerLatency(
    waiting ? `${lesson.id}:${messages.indexOf(waiting)}` : null,
    mode === "answer" && !busy,
  );
  const inputRef = useRef<HTMLTextAreaElement>(null);

  // Where the lesson was rewritten at a new level (D54): a marker before the first message
  // after it, or at the end when none is shown yet.
  const rewritten = lesson.rewritten_at;
  const afterRewrite = rewritten != null ? (messages[rewritten] ?? null) : null;
  const rewriteMarker =
    rewritten != null ? (
      <p className="chat-marker muted small">
        Lesson rewritten
        {lesson.level ? ` at ${lesson.level[0].toUpperCase()}${lesson.level.slice(1)}` : ""}
      </p>
    ) : null;
  const markerPlaced =
    afterRewrite !== null &&
    (shown.includes(afterRewrite) || (afterRewrite === waiting && mode === "answer"));

  // Give focus back to the box once the tutor has replied, so the learner can keep typing.
  useEffect(() => {
    if (!busy) inputRef.current?.focus();
  }, [busy]);

  // A new lesson opens at its start, so a long one isn't read from the bottom up. The chat
  // follows the newest message once the learner has replied, or scrolled down to it; scrolling
  // back up stops that (feedback note).
  const following = useRef(false);
  useEffect(() => {
    following.current = false;
    if (logRef.current) logRef.current.scrollTop = 0;
  }, [lesson.id]);
  useEffect(() => {
    const log = logRef.current;
    if (log && following.current) log.scrollTop = log.scrollHeight;
  }, [lesson.messages, sending, busy, mode]);

  function followIfAtEnd() {
    const log = logRef.current;
    if (log) following.current = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
  }

  async function moreQuestions() {
    following.current = true;
    setBusy(true);
    setError(null);
    try {
      onReply(await api.more(lesson.id));
      setMode("answer");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function send(event: FormEvent) {
    event.preventDefault();
    if (!draft.trim()) return;
    const text = draft;
    const latencyMs = mode === "answer" ? latency.take() : null;
    following.current = true; // their message, then the reply, appear at the bottom
    setSending({ role: "learner", text, mode });
    setDraft("");
    setBusy(true);
    setError(null);
    try {
      onReply(await api.reply(lesson.id, text, mode, latencyMs));
    } catch (err) {
      setDraft(text);
      setError((err as Error).message);
      // It may have arrived after all (D66): reload the lesson to show it if so.
      if (err instanceof ApiError && err.code === MAYBE_SENT) onRecheck?.();
    } finally {
      setSending(null);
      setBusy(false);
    }
  }

  return (
    <div className="chat">
      <div className="chat-log" ref={logRef} aria-live="polite" onScroll={followIfAtEnd}>
        {intro && <div className="chat-intro">{intro}</div>}
        {shown.map((m, i) => (
          <Fragment key={i}>
            {m === afterRewrite && rewriteMarker}
            <Bubble message={m} sources={lesson.sources} />
          </Fragment>
        ))}
        {waiting && mode === "answer" && (
          <>
            {waiting === afterRewrite && rewriteMarker}
            <Bubble message={waiting} sources={lesson.sources} className="returning" />
          </>
        )}
        {rewriteMarker && !markerPlaced && rewriteMarker}
        {busy && <Thinking />}
        {choosing && controls && !busy && (
          <div className="next-choice">
            <p>That's 100%: you've got this one. Keep practicing, or go on?</p>
            <div className="actions">
              <button type="button" className="secondary" onClick={moreQuestions}>
                More questions
              </button>
              <button
                type="button"
                onClick={controls.onAdvance}
                onMouseEnter={() => controls.onPointAtNext?.(true)}
                onMouseLeave={() => controls.onPointAtNext?.(false)}
                title={controls.nextHint && `Next: ${controls.nextHint}`}
              >
                Next lesson →
              </button>
            </div>
          </div>
        )}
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

      {(!lesson.finished || askOnly) && (
        <form onSubmit={send} className="chat-form">
          {controls && !askOnly && (
            <LessonBar lesson={lesson} mode={mode} onMode={setMode} controls={controls} />
          )}
          {!controls && !askOnly && <ModeSwitch lesson={lesson} mode={mode} onMode={setMode} />}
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

function Bubble({
  message: m,
  sources,
  className = "",
}: {
  message: Message;
  sources: Lesson["sources"];
  className?: string;
}) {
  return (
    <p className={`bubble ${m.role} ${m.mode} ${className}`}>
      {m.mode === "ask" && (
        <span className="bubble-tag">{m.role === "learner" ? "Your question" : "Tutor"}</span>
      )}
      {m.role === "tutor" ? <CitedText text={m.text} sources={sources} /> : m.text}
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
          {/* One question per key point of the lesson (TECH_SPEC D65). */}
          {lesson.question_number !== null && lesson.questions !== null && (
            <span className="muted question-count">
              {" "}
              · Question {lesson.question_number} of {lesson.questions}
            </span>
          )}
        </span>
        <span className="meter wide" aria-label={`Your understanding: ${percent}%`}>
          <span style={{ width: `${percent}%` }} />
        </span>
      </div>
      <div className="lesson-bar-row">
        <ModeSwitch lesson={lesson} mode={mode} onMode={onMode} />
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

/** Answer the check, or ask the tutor something. Lessons have it in their bar; quick checks
 * have it on its own (feedback: asking during a refresher). */
function ModeSwitch({
  lesson,
  mode,
  onMode,
}: {
  lesson: Lesson;
  mode: ChatMode;
  onMode: (mode: ChatMode) => void;
}) {
  return (
    <div className="mode-switch" role="tablist" aria-label="Chat mode">
      <button
        type="button"
        role="tab"
        aria-selected={mode === "answer"}
        className={mode === "answer" ? "active" : ""}
        onClick={() => onMode("answer")}
        disabled={!lesson.question_open}
        title={lesson.question_open ? undefined : "Choose More questions to keep practicing"}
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
  );
}
