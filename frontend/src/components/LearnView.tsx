import { useCallback, useEffect, useRef, useState } from "react";

import {
  api,
  type Concept,
  type Curriculum,
  type Lesson,
  type NextStep,
  type ReplyResult,
  type UpNext,
} from "../api";
import { setDevContext } from "../devContext";
import AskQuestion from "./AskQuestion";
import AssessmentPanel from "./AssessmentPanel";
import ConceptGraph from "./ConceptGraph";
import LessonChat from "./LessonChat";
import LoadGauge from "./LoadGauge";
import ResourcesButton from "./ResourcesButton";
import SettingsFlyout from "./SettingsFlyout";

type Phase =
  | { kind: "loading"; message: string }
  | { kind: "lesson"; lesson: Lesson; result: ReplyResult | null }
  | { kind: "choice"; options: Concept[]; suggested: string | null; reason: string | null }
  | { kind: "assessment" }
  | { kind: "done" }
  | { kind: "error"; message: string };

const QUICK_CHECKS: Lesson["reason"][] = ["probe", "review", "verify", "retrieval"];

const REASON_LABELS: Record<Lesson["reason"], string> = {
  new: "New idea",
  continue: "Continuing",
  review: "Quick review",
  verify: "Quick check on something you skipped",
  probe: "A quick question first",
  retrieval: "Quick refresher",
};

interface Props {
  curriculum: Curriculum;
  onProgress: () => void;
  startWithAssessment?: boolean;
}

export default function LearnView({ curriculum, onProgress, startWithAssessment }: Props) {
  const [phase, setPhase] = useState<Phase>({ kind: "loading", message: "Getting ready…" });
  // Two layouts (dev note #74): the conversation in focus while learning, the map in focus
  // when choosing where to go. Switches automatically; the learner can flip it any time.
  const [layout, setLayout] = useState<"chat" | "map">("chat");
  const [hoveredOption, setHoveredOption] = useState<string | null>(null); // dev note #68
  const [showSuggestion, setShowSuggestion] = useState(false); // dev note #66
  const [pointAt, setPointAt] = useState<string | null>(null); // hovered "where next" (#203)
  const [activity, setActivity] = useState(0); // bumps after each answer: re-read the gauge
  useEffect(() => {
    setShowSuggestion(false);
    setPointAt(null);
  }, [phase]);
  useEffect(() => {
    if (phase.kind === "lesson" || phase.kind === "assessment") setLayout("chat");
    else if (phase.kind === "choice" || phase.kind === "done") setLayout("map");
  }, [phase.kind]);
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
    [onProgress],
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
    [show],
  );

  const loadNext = useCallback(
    () => run("Preparing your next step…", () => api.next(curriculum.id)),
    [run, curriculum.id],
  );

  // Load once per curriculum; later steps are driven by the learner. The ref stops React
  // StrictMode's double effect from requesting (and paying for) two lessons in development.
  const loadedFor = useRef<string | null>(null);
  useEffect(() => {
    if (loadedFor.current === curriculum.id) return;
    loadedFor.current = curriculum.id;
    if (startWithAssessment) setPhase({ kind: "assessment" });
    else loadNext();
  }, [curriculum.id, loadNext, startWithAssessment]);

  function selectConcept(concept: Concept) {
    setDevContext({ lastAction: `clicked ${concept.key} (${concept.status})` });
    run(`Getting “${concept.title}” ready…`, () => api.startAt(curriculum.id, concept.key));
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
  const currentKey = lessonPhase?.lesson.concept_key ?? curriculum.current_concept;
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
              onClick={() => setLayout(layout === "chat" ? "map" : "chat")}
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
          <p className="muted">Click any idea to learn it, practice it, or start there.</p>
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
                        <span key={tag} className={`tag ${tag === "Elective" ? "muted-tag" : ""}`}>
                          {tag}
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

        {lessonPhase && (
          <article className="card lesson">
            <div className="lesson-header">
              <div>
                <p className="eyebrow">{REASON_LABELS[lessonPhase.lesson.reason]}</p>
                <h1>{titles.get(lessonPhase.lesson.concept_key)}</h1>
              </div>
              {!QUICK_CHECKS.includes(lessonPhase.lesson.reason) && (
                <ResourcesButton
                  lessonId={lessonPhase.lesson.id}
                  source={curriculum.resource_links}
                />
              )}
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
                <>
                {lessonPhase.lesson.gaps.length > 0 && (
                  <p className="note small">
                    This builds on ideas you haven't covered yet:{" "}
                    {lessonPhase.lesson.gaps.map((key, i) => (
                      <span key={key}>
                        {i > 0 && ", "}
                        <button
                          className="link"
                          onClick={() => {
                            const concept = curriculum.concepts.find((c) => c.key === key);
                            if (concept) selectConcept(concept);
                          }}
                        >
                          {titles.get(key)}
                        </button>
                      </span>
                    ))}
                    . We'll explain what you need as we go, or you can learn one of them first.
                  </p>
                )}
                {lessonPhase.lesson.explanation && (
                  <>
                    <p className="explanation">{lessonPhase.lesson.explanation}</p>
                    <p className="example">
                      <strong>Example: </strong>
                      {lessonPhase.lesson.example}
                    </p>
                    {lessonPhase.lesson.new_terms.length > 0 && (
                      <p className="muted small">New terms: {lessonPhase.lesson.new_terms.join(", ")}</p>
                    )}
                  </>
                )}
                </>
              }
              controls={
                QUICK_CHECKS.includes(lessonPhase.lesson.reason)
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

function lessons(count: number): string {
  return `${count} ${count === 1 ? "lesson" : "lessons"}`;
}

/** "Emergency fund", for "Up next" under the map and the Next button's tooltip (dev note #203). */
function upNextText(next: UpNext, titles: Map<string, string>): string {
  if (next.kind === "done") return "nothing left for now; you've covered the map";
  if (next.kind === "choice") {
    const names = next.options.map((key) => titles.get(key) ?? key);
    return `you choose a direction (${names.join(" or ")})`;
  }
  const title = titles.get(next.concept_key ?? "") ?? "";
  const kinds: Partial<Record<Lesson["reason"], string>> = {
    review: " (a quick review)",
    verify: " (a quick check on something you skipped)",
    probe: " (a quick question first)",
    retrieval: " (a quick refresher)",
  };
  return `${title}${kinds[next.reason ?? "new"] ?? ""}`;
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
