import { useState } from "react";

import { api, type Curriculum, type Lesson, type ReplyResult } from "../../api";
import { SourcesButton } from "../Citations";
import LessonChat from "../LessonChat";
import ResourcesButton from "../ResourcesButton";
import { REASON_LABELS } from "../../lib/wording";
import LessonIntro from "./LessonIntro";

// A review of something already learned, with no lesson first (an early one included, D73):
// its own color and title so it isn't mistaken for the next lesson (TECH_SPEC D34).
const REFRESHERS: ReadonlySet<Lesson["reason"]> = new Set(["review", "retrieval"]);

interface Props {
  lesson: Lesson;
  result: ReplyResult | null; // the last reply, for a finished quick check's outcome
  curriculum: Curriculum;
  titles: Map<string, string>;
  nextHint?: string;
  onGap: (key: string) => void;
  onAdvance: () => void;
  onMoveOn: () => void;
  onPointAtNext: (pointing: boolean) => void;
  onReply: (result: ReplyResult) => void;
  onContinue: () => void;
}

/** A lesson or a quick check: the heading, why it's here, and the conversation. */
export default function LessonPanel({
  lesson,
  result,
  curriculum,
  titles,
  nextHint,
  onGap,
  onAdvance,
  onMoveOn,
  onPointAtNext,
  onReply,
  onContinue,
}: Props) {
  const refresher = REFRESHERS.has(lesson.reason);
  return (
    <article className={`card lesson ${refresher ? "refresher" : ""}`}>
      <div className="lesson-header">
        <div>
          <p className="eyebrow">
            {refresher && "🔁 "}
            {REASON_LABELS[lesson.reason]}
          </p>
          <h1>
            {titles.get(lesson.concept_key)}
            {refresher && " Review"}
          </h1>
          {refresher && (
            <p className="refresher-note small">
              A question on something you've already learned, to keep it fresh. No new lesson this
              time.
            </p>
          )}
        </div>
        <div className="actions">
          {lesson.is_quick_check && !lesson.explanation && !lesson.finished && (
            <ReviewButton lessonId={lesson.id} onReply={onReply} />
          )}
          <SourcesButton sources={lesson.sources} failed={lesson.sources_failed} />
          {!lesson.is_quick_check && (
            <ResourcesButton
              key={`${lesson.id}:${curriculum.resource_links}`}
              lessonId={lesson.id}
              source={curriculum.resource_links}
            />
          )}
        </div>
      </div>
      {lesson.why && <p className="muted small why">{lesson.why}</p>}
      {lesson.reason === "probe" && curriculum.focus_concept && (
        <p className="muted">
          Before we teach “{titles.get(curriculum.focus_concept)}”, a quick question about something
          it builds on, so we can explain it at the right level. Not sure? Just say so.
        </p>
      )}
      <RewriteOffer lesson={lesson} level={curriculum.complexity} onReply={onReply} />
      <LessonChat
        // A rewrite opens the chat afresh at the new lesson's start (D54).
        key={`${lesson.id}:${lesson.level}`}
        lesson={lesson}
        intro={<LessonIntro lesson={lesson} titles={titles} onGap={onGap} />}
        controls={
          lesson.is_quick_check ? undefined : { onAdvance, onMoveOn, nextHint, onPointAtNext }
        }
        onReply={onReply}
        onRecheck={onContinue}
      />
      {lesson.finished && result && (
        <QuickCheckOutcome reason={lesson.reason} result={result} onContinue={onContinue} />
      )}
    </article>
  );
}

function QuickCheckOutcome({
  reason,
  result,
  onContinue,
}: {
  reason: Lesson["reason"];
  result: ReplyResult;
  onContinue: () => void;
}) {
  let message: string;
  if (reason === "retrieval") {
    message = result.passed
      ? "Still there: nicely recalled."
      : "No problem. We'll bring it back for a proper review soon.";
  } else if (reason === "probe") {
    message = result.passed
      ? "You already know this. We'll build on it."
      : "Thanks, that helps. We'll cover what you need along the way.";
  } else {
    message = result.passed
      ? "Nicely done: that's still solid."
      : "Thanks! We'll come back to this one later to practice it some more.";
  }
  return (
    <div className={`feedback ${result.passed ? "good" : ""}`}>
      <p>{message}</p>
      <button onClick={onContinue}>Continue</button>
    </div>
  );
}

const LEVEL_NAMES: Record<Curriculum["complexity"], string> = {
  easy: "Easy",
  medium: "Medium",
  hard: "Hard",
};

/** The map's level changed since this lesson was written: offer to rewrite it, and a
 * question waiting at the start of a round, at the new level (TECH_SPEC D54). Answers and
 * progress stay. Only where the lesson is open; later lessons are written at the new level. */
function RewriteOffer({
  lesson,
  level,
  onReply,
}: {
  lesson: Lesson;
  level: Curriculum["complexity"];
  onReply: (result: ReplyResult) => void;
}) {
  const [dismissed, setDismissed] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const offer = `${lesson.id}:${level}`; // changing the level again offers again

  if (
    lesson.finished ||
    lesson.is_quick_check ||
    !lesson.explanation ||
    !lesson.level ||
    lesson.level === level ||
    dismissed === offer
  ) {
    return null;
  }

  async function rewrite() {
    setBusy(true);
    setError(null);
    try {
      onReply(await api.rewriteLesson(lesson.id));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="rewrite-offer" role="status">
      <span>
        This lesson was written at {LEVEL_NAMES[lesson.level]}.{busy && " Rewriting…"}
      </span>
      {!busy && (
        <span className="actions">
          <button type="button" onClick={() => void rewrite()}>
            Rewrite it at {LEVEL_NAMES[level]}
          </button>
          <button type="button" className="secondary" onClick={() => setDismissed(offer)}>
            Keep it
          </button>
        </span>
      )}
      {error && <p className="error small">{error}</p>}
    </div>
  );
}

/** A quick check asks with no lesson first: this brings the lesson on its idea back, above
 * the conversation (TECH_SPEC D68). For an idea placement skipped, one is written now. */
function ReviewButton({
  lessonId,
  onReply,
}: {
  lessonId: string;
  onReply: (result: ReplyResult) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function review() {
    setBusy(true);
    setError(null);
    try {
      onReply(await api.reviewLesson(lessonId));
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <>
      <button
        type="button"
        className="secondary"
        onClick={() => void review()}
        disabled={busy}
        aria-label="Review the lesson"
        title="Look back at the lesson on this idea"
      >
        📖
        <span className="button-label">{busy ? " Finding the lesson…" : " Review the lesson"}</span>
      </button>
      {error && <span className="error small">{error}</span>}
    </>
  );
}
