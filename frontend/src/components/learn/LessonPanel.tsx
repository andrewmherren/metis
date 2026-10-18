import type { Curriculum, Lesson, ReplyResult } from "../../api";
import { SourcesButton } from "../Citations";
import LessonChat from "../LessonChat";
import ResourcesButton from "../ResourcesButton";
import LessonIntro from "./LessonIntro";

const REASON_LABELS: Record<Lesson["reason"], string> = {
  new: "New idea",
  continue: "Continuing",
  review: "Quick review",
  verify: "Quick check on something you skipped",
  probe: "A quick question first",
  retrieval: "Quick refresher",
};

// A question on something already learned, with no lesson first: it gets its own color and
// title so it isn't mistaken for the next lesson (TECH_SPEC D34).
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
            {refresher && " Refresher"}
          </h1>
          {refresher && (
            <p className="refresher-note small">
              A question on something you've already learned, to keep it fresh. No new lesson
              this time.
            </p>
          )}
        </div>
        <div className="actions">
          <SourcesButton sources={lesson.sources} />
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
          Before we teach “{titles.get(curriculum.focus_concept)}”, a quick question about
          something it builds on, so we can explain it at the right level. Not sure? Just say so.
        </p>
      )}
      <LessonChat
        key={lesson.id}
        lesson={lesson}
        intro={<LessonIntro lesson={lesson} titles={titles} onGap={onGap} />}
        controls={
          lesson.is_quick_check
            ? undefined
            : { onAdvance, onMoveOn, nextHint, onPointAtNext }
        }
        onReply={onReply}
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
