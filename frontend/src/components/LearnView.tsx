import { useCallback, useEffect, useRef, useState } from "react";

import {
  api,
  type Concept,
  type Curriculum,
  type Lesson,
  type NextStep,
  type PastSession,
  type ReplyResult,
} from "../api";
import { setDevContext } from "../devContext";
import AskQuestion from "./AskQuestion";
import { CitedText, SourcesButton } from "./Citations";
import AssessmentPanel from "./AssessmentPanel";
import ConceptGraph from "./ConceptGraph";
import LessonChat from "./LessonChat";
import LoadGauge from "./LoadGauge";
import { lessons, upNextText } from "../lib/wording";
import ResourcesButton from "./ResourcesButton";
import SettingsFlyout from "./SettingsFlyout";

type Phase =
  | { kind: "loading"; message: string }
  | { kind: "lesson"; lesson: Lesson; result: ReplyResult | null }
  | { kind: "revisit"; lesson: Lesson; earlier: PastSession[] } // a learned concept, looked back on
  | { kind: "choice"; options: Concept[]; suggested: string | null; reason: string | null }
  | { kind: "assessment" }
  | { kind: "done" }
  | { kind: "error"; message: string };

type Layout = "chat" | "map";

const DEFAULT_LAYOUT: Record<Phase["kind"], Layout> = {
  loading: "chat",
  lesson: "chat",
  revisit: "chat",
  assessment: "chat",
  error: "chat",
  choice: "map",
  done: "map",
};

const REASON_LABELS: Record<Lesson["reason"], string> = {
  new: "New idea",
  continue: "Continuing",
  review: "Quick review",
  verify: "Quick check on something you skipped",
  probe: "A quick question first",
  retrieval: "Quick refresher",
};

// A question on something already learned, with no lesson first: it gets its own color and
// title so it isn't mistaken for the next lesson (feedback #3).
const REFRESHERS: ReadonlySet<Lesson["reason"]> = new Set(["review", "retrieval"]);

interface Props {
  curriculum: Curriculum;
  onProgress: () => void;
  startWithAssessment?: boolean;
}

export default function LearnView({ curriculum, onProgress, startWithAssessment }: Props) {
  const [phase, setPhaseState] = useState<Phase>(() =>
    startWithAssessment ? { kind: "assessment" } : { kind: "loading", message: "Getting ready…" },
  );
  const [hoveredOption, setHoveredOption] = useState<string | null>(null); // dev note #68
  const [showSuggestion, setShowSuggestion] = useState(false); // dev note #66
  const [pointAt, setPointAt] = useState<string | null>(null); // hovered "where next" (#203)
  const [activity, setActivity] = useState(0); // bumps after each answer: re-read the gauge
  // Two layouts (dev note #74): the conversation in focus while learning, the map in focus
  // when choosing where to go. The learner can flip it; their choice lasts for this phase.
  const [layoutChoice, setLayoutChoice] = useState<{ kind: Phase["kind"]; layout: Layout }>();
  const layout =
    layoutChoice?.kind === phase.kind ? layoutChoice.layout : DEFAULT_LAYOUT[phase.kind];

  // A new phase starts with nothing hovered or suggested.
  const setPhase = useCallback((next: Phase) => {
    setPhaseState(next);
    setShowSuggestion(false);
    setPointAt(null);
  }, []);
  const titles = new Map(curriculum.concepts.map((c) => [c.key, c.title]));

  const show = useCallback(
    (step: NextStep) => {
      if (step.kind === "lesson") setPhase({ kind: "lesson", lesson: step.lesson, result: null });
      else if (step.kind === "choice")
        setPhase({
          kind: "choice",
          options: step.options,
          suggested: step.suggested,
          reason: step.suggestion_reason,
        });
      else setPhase({ kind: "done" });
      setActivity((n) => n + 1);
      onProgress();
    },
    [onProgress, setPhase],
  );

  const run = useCallback(
    async (message: string, action: () => Promise<NextStep>) => {
      setPhase({ kind: "loading", message });
      try {
        show(await action());
      } catch (err) {
        setPhase({ kind: "error", message: (err as Error).message });
      }
    },
    [show, setPhase],
  );

  const loadNext = useCallback(
    () => run("Preparing your next step…", () => api.next(curriculum.id)),
    [run, curriculum.id],
  );

  // Load once (the page keys this view by curriculum); later steps are driven by the learner.
  // The ref stops React StrictMode's double effect from requesting (and paying for) two
  // lessons in development. The initial phase is already "loading", so only the result is set.
  const loaded = useRef(false);
  useEffect(() => {
    if (loaded.current || startWithAssessment) return;
    loaded.current = true;
    api.next(curriculum.id).then(show, (err: Error) => {
      setPhase({ kind: "error", message: err.message });
    });
  }, [curriculum.id, show, setPhase, startWithAssessment]);

  function selectConcept(concept: Concept) {
    setDevContext({ lastAction: `clicked ${concept.key} (${concept.status})` });
    if (concept.status === "passed") void revisit(concept);
    else practice(concept);
  }

  /** Start at a concept: learn it, or (if already learned) a practice check. */
  function practice(concept: Concept) {
    run(`Getting “${concept.title}” ready…`, () => api.startAt(curriculum.id, concept.key));
  }

  // A learned concept opens as the learner left it: its lesson, conversation and refreshers.
  // Never taught here (passed by a check)? Then a practice check, as before.
  async function revisit(concept: Concept) {
    setPhase({ kind: "loading", message: `Opening “${concept.title}”…` });
    try {
      const history = await api.history(curriculum.id, concept.key);
      if (history.lesson)
        setPhase({ kind: "revisit", lesson: history.lesson, earlier: history.earlier });
      else show(await api.startAt(curriculum.id, concept.key));
    } catch (err) {
      setPhase({ kind: "error", message: (err as Error).message });
    }
  }

  async function moveOn(key: string) {
    await api.moveOn(curriculum.id, key);
    loadNext();
  }

  function advance(lessonId: string) {
    setDevContext({ lastAction: "advanced" });
    run("Preparing your next step…", () => api.advance(lessonId));
  }

  const lessonPhase = phase.kind === "lesson" ? phase : null;
  useEffect(() => {
    setDevContext({
      curriculumId: curriculum.id,
      lessonId: phase.kind === "lesson" ? phase.lesson.id : undefined,
      phase: phase.kind === "lesson" && phase.lesson.finished ? "lesson (finished)" : phase.kind,
    });
  }, [curriculum.id, phase]);
  const revisitPhase = phase.kind === "revisit" ? phase : null;
  const currentKey =
    (lessonPhase ?? revisitPhase)?.lesson.concept_key ?? curriculum.current_concept;
  const upNext = lessonPhase && !lessonPhase.lesson.finished ? lessonPhase.lesson.up_next : null;
  const nextKey = upNext?.kind === "lesson" ? upNext.concept_key : null;
  const nextHint = upNext ? upNextText(upNext, titles) : undefined;

  return (
    <div className={`learn layout-${layout}`}>
      <section className="card map-panel">
        <div className="map-header">
          <h2>{curriculum.topic}</h2>
          <div className="actions">
            <button
              className="secondary icon"
              onClick={() =>
                setLayoutChoice({ kind: phase.kind, layout: layout === "chat" ? "map" : "chat" })
              }
              title={layout === "chat" ? "Make the map bigger" : "Make the conversation bigger"}
              aria-label={layout === "chat" ? "Expand map" : "Shrink map"}
            >
              {layout === "chat" ? "⤢" : "⤡"}
            </button>
            <button
              className="secondary"
              onClick={() => setPhase({ kind: "assessment" })}
              disabled={phase.kind === "assessment"}
              title="A few questions to place you on the map"
            >
              📋 Brief assessment
            </button>
            <SettingsFlyout curriculum={curriculum} onChanged={onProgress} />
          </div>
        </div>
        <ConceptGraph
          concepts={curriculum.concepts}
          currentKey={currentKey}
          onSelect={selectConcept}
          highlightKey={
            phase.kind === "choice"
              ? (hoveredOption ?? (showSuggestion ? phase.suggested : null))
              : pointAt
          }
          nextKey={nextKey}
        />
        <div className="map-info small">
          {nextHint && (
            <p
              className={nextKey ? "pointable" : undefined}
              onMouseEnter={() => setPointAt(nextKey)}
              onMouseLeave={() => setPointAt(null)}
            >
              <span className="next-ring" aria-hidden /> <strong>Up next:</strong>{" "}
              {nextHint}
            </p>
          )}
          {curriculum.lessons_to_goal !== null && (
            <p title="The fewest lessons until you learn an idea that serves what you asked about.">
              <strong>Shortest path to your goal:</strong> {lessons(curriculum.lessons_to_goal)}
            </p>
          )}
          {curriculum.recommended_to_goal !== null && (
            <p title="Lessons to cover every important idea that serves what you asked about, plus what they build on.">
              <strong>Recommended path to your goal:</strong>{" "}
              {lessons(curriculum.recommended_to_goal)}
            </p>
          )}
          <LoadGauge refreshKey={activity} />
          <p className="muted">Click any idea to learn it or start there, or to look back at one you know.</p>
        </div>
      </section>

      <div className="learn-main">
        {phase.kind === "loading" && (
          <p className="card muted status-line">
            <span className="spinner" aria-hidden /> {phase.message}
          </p>
        )}

        {phase.kind === "assessment" && (
          <AssessmentPanel
            curriculumId={curriculum.id}
            onDone={() => {
              onProgress();
              loadNext();
            }}
            onCancel={loadNext}
          />
        )}

        {phase.kind === "error" && (
          <div className="card">
            <p className="error">{phase.message}</p>
            <button onClick={loadNext}>Try again</button>
          </div>
        )}

        {phase.kind === "done" && (
          <div className="card">
            <h1>You've learned everything on this map 🎉</h1>
            <p className="muted">Come back later; we'll bring ideas back when they're due for a review.</p>
          </div>
        )}

        {phase.kind === "choice" && (
          <div className="card">
            <div className="lesson-header">
              <h1>Which way next?</h1>
              {phase.suggested && (
                <button className="secondary" onClick={() => setShowSuggestion(true)}>
                  ✨ Suggest a path
                </button>
              )}
            </div>
            <p className="muted">A few directions open up from here. Pick the one that interests you most.</p>
            {showSuggestion && phase.reason && (
              <p className="note small">
                <strong>Suggested: </strong>
                {titles.get(phase.suggested ?? "")}. {phase.reason}
              </p>
            )}
            <div className="choices">
              {phase.options.map((option) => (
                <button
                  key={option.key}
                  className={`choice ${showSuggestion && option.key === phase.suggested ? "suggested" : ""}`}
                  onMouseEnter={() => setHoveredOption(option.key)}
                  onMouseLeave={() => setHoveredOption(null)}
                  onFocus={() => setHoveredOption(option.key)}
                  onBlur={() => setHoveredOption(null)}
                  onClick={() =>
                    run(`Getting “${option.title}” ready…`, () =>
                      api.choose(curriculum.id, option.key),
                    )
                  }
                >
                  <span className="eyebrow">{option.area}</span>
                  <strong>{option.title}</strong>
                  {option.tags.length > 0 && (
                    <span className="tags">
                      {option.tags.map((tag) => (
                        <span
                          key={tag.code}
                          className={`tag ${tag.code === "elective" ? "muted-tag" : ""}`}
                        >
                          {tag.label}
                        </span>
                      ))}
                    </span>
                  )}
                  <span className="muted small">{option.why_it_matters}</span>
                </button>
              ))}
            </div>
          </div>
        )}

        {revisitPhase && (
          <article className="card lesson revisit">
            <div className="lesson-header">
              <div>
                <p className="eyebrow">✓ Learned: looking back</p>
                <h1>{titles.get(revisitPhase.lesson.concept_key)}</h1>
              </div>
              <div className="actions">
                <SourcesButton sources={revisitPhase.lesson.sources} />
                <button
                  className="secondary"
                  onClick={() => {
                    const concept = curriculum.concepts.find(
                      (c) => c.key === revisitPhase.lesson.concept_key,
                    );
                    if (concept) practice(concept);
                  }}
                  title="A fresh question on this, to check it's still there"
                >
                  Quiz me on this
                </button>
                <button className="secondary" onClick={loadNext}>
                  Back to where I was
                </button>
              </div>
            </div>
            <LessonChat
              key={revisitPhase.lesson.id}
              lesson={revisitPhase.lesson}
              askOnly
              intro={
                <>
                  <LessonIntro lesson={revisitPhase.lesson} titles={titles} />
                  <EarlierSessions sessions={revisitPhase.earlier} />
                </>
              }
              onReply={(result) => {
                setActivity((n) => n + 1);
                setPhase({ ...revisitPhase, lesson: result.lesson });
              }}
            />
          </article>
        )}

        {lessonPhase && (
          <article
            className={`card lesson ${REFRESHERS.has(lessonPhase.lesson.reason) ? "refresher" : ""}`}
          >
            <div className="lesson-header">
              <div>
                <p className="eyebrow">
                  {REFRESHERS.has(lessonPhase.lesson.reason) && "🔁 "}
                  {REASON_LABELS[lessonPhase.lesson.reason]}
                </p>
                <h1>
                  {titles.get(lessonPhase.lesson.concept_key)}
                  {REFRESHERS.has(lessonPhase.lesson.reason) && " Refresher"}
                </h1>
                {REFRESHERS.has(lessonPhase.lesson.reason) && (
                  <p className="refresher-note small">
                    A question on something you've already learned, to keep it fresh. No new
                    lesson this time.
                  </p>
                )}
              </div>
              <div className="actions">
                <SourcesButton sources={lessonPhase.lesson.sources} />
                {!lessonPhase.lesson.is_quick_check && (
                  <ResourcesButton
                    key={`${lessonPhase.lesson.id}:${curriculum.resource_links}`}
                    lessonId={lessonPhase.lesson.id}
                    source={curriculum.resource_links}
                  />
                )}
              </div>
            </div>
            {lessonPhase.lesson.why && <p className="muted small why">{lessonPhase.lesson.why}</p>}
            {lessonPhase.lesson.reason === "probe" && curriculum.focus_concept && (
              <p className="muted">
                Before we teach “{titles.get(curriculum.focus_concept)}”, a quick question about
                something it builds on, so we can explain it at the right level. Not sure? Just
                say so.
              </p>
            )}
            <LessonChat
              key={lessonPhase.lesson.id}
              lesson={lessonPhase.lesson}
              intro={
                <LessonIntro
                  lesson={lessonPhase.lesson}
                  titles={titles}
                  onGap={(key) => {
                    const concept = curriculum.concepts.find((c) => c.key === key);
                    if (concept) selectConcept(concept);
                  }}
                />
              }
              controls={
                lessonPhase.lesson.is_quick_check
                  ? undefined
                  : {
                      onAdvance: () => advance(lessonPhase.lesson.id),
                      onMoveOn: () => moveOn(lessonPhase.lesson.concept_key),
                      nextHint,
                      onPointAtNext: (pointing) => setPointAt(pointing ? nextKey : null),
                    }
              }
              onReply={(result) => {
                setActivity((n) => n + 1);
                setPhase({ ...lessonPhase, lesson: result.lesson, result });
                if (result.round_done) onProgress();
              }}
            />

            {lessonPhase.lesson.finished && lessonPhase.result && (
              <QuickCheckOutcome
                probe={lessonPhase.lesson.reason === "probe"}
                retrieval={lessonPhase.lesson.reason === "retrieval"}
                result={lessonPhase.result}
                onContinue={loadNext}
              />
            )}
          </article>
        )}

        {!lessonPhase && phase.kind !== "assessment" && (
          <AskQuestion curriculumId={curriculum.id} />
        )}
      </div>
    </div>
  );
}

/** The lesson's own text: what it bridges, the explanation, the example, new terms. */
function LessonIntro({
  lesson,
  titles,
  onGap,
}: {
  lesson: Lesson;
  titles: Map<string, string>;
  onGap?: (key: string) => void;
}) {
  return (
    <>
      {lesson.gaps.length > 0 && onGap && (
        <p className="note small">
          This builds on ideas you haven't covered yet:{" "}
          {lesson.gaps.map((key, i) => (
            <span key={key}>
              {i > 0 && ", "}
              <button className="link" onClick={() => onGap(key)}>
                {titles.get(key)}
              </button>
            </span>
          ))}
          . We'll explain what you need as we go, or you can learn one of them first.
        </p>
      )}
      {lesson.explanation && (
        <>
          <p className="explanation">
            <CitedText text={lesson.explanation} sources={lesson.sources} />
          </p>
          <p className="example">
            <strong>Example: </strong>
            <CitedText text={lesson.example ?? ""} sources={lesson.sources} />
          </p>
          {lesson.new_terms.length > 0 && (
            <p className="muted small">New terms: {lesson.new_terms.join(", ")}</p>
          )}
        </>
      )}
    </>
  );
}

const PAST_LABELS: Record<PastSession["reason"], string> = {
  new: "Earlier lesson",
  continue: "Earlier lesson",
  review: "Review",
  verify: "Check",
  probe: "Question before a lesson",
  retrieval: "Refresher",
};

/** Refreshers and other sessions on a learned concept, collapsed until wanted. */
function EarlierSessions({ sessions }: { sessions: PastSession[] }) {
  if (sessions.length === 0) return null;
  return (
    <details className="earlier-sessions">
      <summary className="small">
        {sessions.length === 1 ? "1 other session" : `${sessions.length} other sessions`} on
        this idea (refreshers and checks)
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

function QuickCheckOutcome({
  probe,
  retrieval,
  result,
  onContinue,
}: {
  probe: boolean;
  retrieval: boolean;
  result: ReplyResult;
  onContinue: () => void;
}) {
  let message: string;
  if (retrieval) {
    message = result.passed
      ? "Still there: nicely recalled."
      : "No problem. We'll bring it back for a proper review soon.";
  } else if (probe) {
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
