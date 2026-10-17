import { useCallback, useEffect, useRef, useState } from "react";

import {
  api,
  type Concept,
  type Curriculum,
  type Lesson,
  type NextStep,
  type ReplyResult,
} from "../api";
import { setDevContext } from "../devContext";
import AskQuestion from "./AskQuestion";
import CheckChat from "./CheckChat";
import ConceptGraph from "./ConceptGraph";
import SettingsFlyout from "./SettingsFlyout";

type Phase =
  | { kind: "loading"; message: string }
  | { kind: "lesson"; lesson: Lesson; result: ReplyResult | null }
  | { kind: "choice"; options: Concept[] }
  | { kind: "done" }
  | { kind: "error"; message: string };

const REASON_LABELS: Record<Lesson["reason"], string> = {
  new: "New idea",
  continue: "Let's try that again",
  review: "Quick review",
  verify: "Quick check on something you skipped",
  probe: "A quick question first",
};

interface Props {
  curriculum: Curriculum;
  onProgress: () => void;
}

export default function LearnView({ curriculum, onProgress }: Props) {
  const [phase, setPhase] = useState<Phase>({ kind: "loading", message: "Getting ready…" });
  const titles = new Map(curriculum.concepts.map((c) => [c.key, c.title]));

  const show = useCallback(
    (step: NextStep) => {
      if (step.kind === "lesson") setPhase({ kind: "lesson", lesson: step.lesson, result: null });
      else if (step.kind === "choice") setPhase({ kind: "choice", options: step.options });
      else setPhase({ kind: "done" });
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
    loadNext();
  }, [curriculum.id, loadNext]);

  function selectConcept(concept: Concept) {
    setDevContext({ lastAction: `clicked ${concept.key} (${concept.status})` });
    run(`Getting “${concept.title}” ready…`, () => api.startAt(curriculum.id, concept.key));
  }

  async function moveOn(key: string) {
    await api.moveOn(curriculum.id, key);
    loadNext();
  }

  const lessonPhase = phase.kind === "lesson" ? phase : null;
  useEffect(() => {
    setDevContext({
      curriculumId: curriculum.id,
      lessonId: phase.kind === "lesson" ? phase.lesson.id : undefined,
      phase: phase.kind === "lesson" && phase.result ? "lesson (finished)" : phase.kind,
    });
  }, [curriculum.id, phase]);
  const currentKey = lessonPhase?.lesson.concept_key ?? curriculum.current_concept;

  return (
    <div className="learn">
      <section className="card map-panel">
        <div className="map-header">
          <h2>{curriculum.topic}</h2>
          <SettingsFlyout curriculum={curriculum} onChanged={onProgress} />
        </div>
        <ConceptGraph
          concepts={curriculum.concepts}
          currentKey={currentKey}
          onSelect={selectConcept}
          height={420}
        />
        <p className="muted small">Click any idea to learn it, practice it, or start there.</p>
      </section>

      <div className="learn-main">
        {phase.kind === "loading" && (
          <p className="card muted status-line">
            <span className="spinner" aria-hidden /> {phase.message}
          </p>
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
            <h1>Which way next?</h1>
            <p className="muted">A few directions open up from here. Pick the one that interests you most.</p>
            <div className="choices">
              {phase.options.map((option) => (
                <button
                  key={option.key}
                  className="choice"
                  onClick={() =>
                    run(`Getting “${option.title}” ready…`, () =>
                      api.choose(curriculum.id, option.key),
                    )
                  }
                >
                  <span className="eyebrow">{option.area}</span>
                  <strong>{option.title}</strong>
                  <span className="muted small">{option.why_it_matters}</span>
                </button>
              ))}
            </div>
          </div>
        )}

        {lessonPhase && (
          <article className="card lesson">
            <p className="eyebrow">{REASON_LABELS[lessonPhase.lesson.reason]}</p>
            <h1>{titles.get(lessonPhase.lesson.concept_key)}</h1>
            {lessonPhase.lesson.reason === "probe" && curriculum.focus_concept && (
              <p className="muted">
                Before we teach “{titles.get(curriculum.focus_concept)}”, a quick question about
                something it builds on, so we can explain it at the right level. Not sure? Just
                say so.
              </p>
            )}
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

            <CheckChat
              key={lessonPhase.lesson.id}
              lesson={lessonPhase.lesson}
              onFinished={(result) => {
                setPhase({ ...lessonPhase, result });
                onProgress();
              }}
            />

            {lessonPhase.result && (
              <Outcome
                probe={lessonPhase.lesson.reason === "probe"}
                result={lessonPhase.result}
                onContinue={loadNext}
                onMoveOn={() => moveOn(lessonPhase.lesson.concept_key)}
              />
            )}
          </article>
        )}

        <AskQuestion curriculumId={curriculum.id} />
      </div>
    </div>
  );
}

function Outcome({
  probe,
  result,
  onContinue,
  onMoveOn,
}: {
  probe: boolean;
  result: ReplyResult;
  onContinue: () => void;
  onMoveOn: () => void;
}) {
  if (probe) {
    return (
      <div className={`feedback ${result.passed ? "good" : ""}`}>
        <p>
          {result.passed
            ? "You already know this. We'll build on it."
            : "Thanks, that helps. We'll cover what you need along the way."}
        </p>
        <button onClick={onContinue}>Continue</button>
      </div>
    );
  }
  if (result.passed) {
    return (
      <div className="feedback good">
        <p>
          <strong>Learned!</strong> You can build on this now.
        </p>
        <button onClick={onContinue}>Continue</button>
      </div>
    );
  }
  if (result.can_move_on) {
    return (
      <div className="feedback">
        <p>
          You're getting there. We recommend another go at this before moving on, since the next
          ideas build on it.
        </p>
        <div className="actions">
          <button onClick={onContinue}>Keep practicing</button>
          <button className="secondary" onClick={onMoveOn}>
            Move on anyway
          </button>
        </div>
      </div>
    );
  }
  return (
    <div className="feedback">
      <p>Thanks! We'll come back to this one later to practice it some more.</p>
      <button onClick={onContinue}>Continue</button>
    </div>
  );
}
