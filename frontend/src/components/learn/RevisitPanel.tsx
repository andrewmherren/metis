import type { Lesson, PastSession, ReplyResult } from "../../api";
import { SourcesButton } from "../Citations";
import LessonChat from "../LessonChat";
import LessonIntro from "./LessonIntro";

const PAST_LABELS: Record<PastSession["reason"], string> = {
  new: "Earlier lesson",
  continue: "Earlier lesson",
  review: "Review",
  verify: "Check",
  probe: "Question before a lesson",
  retrieval: "Review",
};

/** A learned concept as the learner left it (TECH_SPEC D34): the lesson still takes questions. */
export default function RevisitPanel({
  lesson,
  earlier,
  titles,
  onQuiz,
  onBack,
  onReply,
}: {
  lesson: Lesson;
  earlier: PastSession[];
  titles: Map<string, string>;
  onQuiz: () => void;
  onBack: () => void;
  onReply: (result: ReplyResult) => void;
}) {
  return (
    <article className="card lesson revisit">
      <div className="lesson-header">
        <div>
          <p className="eyebrow">✓ Learned: looking back</p>
          <h1>{titles.get(lesson.concept_key)}</h1>
        </div>
        <div className="actions">
          <SourcesButton sources={lesson.sources} failed={lesson.sources_failed} />
          <button
            className="secondary"
            onClick={onQuiz}
            title="A fresh question on this, to check it's still there"
          >
            Quiz me on this
          </button>
          <button className="secondary" onClick={onBack}>
            Back to where I was
          </button>
        </div>
      </div>
      <LessonChat
        key={lesson.id}
        lesson={lesson}
        askOnly
        intro={
          <>
            <LessonIntro lesson={lesson} titles={titles} />
            <EarlierSessions sessions={earlier} />
          </>
        }
        onReply={onReply}
      />
    </article>
  );
}

/** Reviews and other sessions on a learned concept, collapsed until wanted. */
function EarlierSessions({ sessions }: { sessions: PastSession[] }) {
  if (sessions.length === 0) return null;
  return (
    <details className="earlier-sessions">
      <summary className="small">
        {sessions.length === 1 ? "1 other session" : `${sessions.length} other sessions`} on
        this idea (reviews and checks)
      </summary>
      {sessions.map((session, i) => (
        <section key={i} className="earlier-session">
          <p className="muted small">
            {PAST_LABELS[session.reason]} ·{" "}
            {new Date(session.finished_at).toLocaleDateString(undefined, {
              month: "short",
              day: "numeric",
            })}
            {session.passed !== null && (session.passed ? " · recalled" : " · needed practice")}
          </p>
          {session.messages.map((m, j) => (
            <p key={j} className={`bubble ${m.role} ${m.mode}`}>
              {m.text}
            </p>
          ))}
        </section>
      ))}
    </details>
  );
}
