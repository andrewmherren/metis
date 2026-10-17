import { type FormEvent, useCallback, useEffect, useState } from "react";

import { api, type AnswerResult, type Curriculum, type Lesson } from "../api";
import AskQuestion from "./AskQuestion";
import ConceptSidebar from "./ConceptSidebar";

type Phase =
  | { kind: "loading" }
  | { kind: "lesson"; lesson: Lesson }
  | { kind: "grading"; lesson: Lesson }
  | { kind: "feedback"; lesson: Lesson; result: AnswerResult }
  | { kind: "done" }
  | { kind: "error"; message: string };

const REASON_LABELS: Record<Lesson["reason"], string> = {
  new: "New idea",
  continue: "Let's try that again",
  review: "Quick review",
};

interface Props {
  curriculum: Curriculum;
  onProgress: () => void;
}

export default function LearnView({ curriculum, onProgress }: Props) {
  const [phase, setPhase] = useState<Phase>({ kind: "loading" });
  const [answer, setAnswer] = useState("");
  const titles = new Map(curriculum.concepts.map((c) => [c.key, c.title]));

  const loadLesson = useCallback(async () => {
    setPhase({ kind: "loading" });
    setAnswer("");
    try {
      const { lesson } = await api.currentLesson(curriculum.id);
      setPhase(lesson ? { kind: "lesson", lesson } : { kind: "done" });
    } catch (err) {
      setPhase({ kind: "error", message: (err as Error).message });
    }
  }, [curriculum.id]);

  useEffect(() => {
    loadLesson();
  }, [loadLesson]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (phase.kind !== "lesson") return;
    const lesson = phase.lesson;
    setPhase({ kind: "grading", lesson });
    try {
      const result = await api.answer(lesson.id, answer);
      setPhase({ kind: "feedback", lesson, result });
      onProgress();
    } catch (err) {
      setPhase({ kind: "error", message: (err as Error).message });
    }
  }

  const currentKey = "lesson" in phase ? phase.lesson.concept_key : null;

  return (
    <div className="learn">
      <ConceptSidebar concepts={curriculum.concepts} currentKey={currentKey} />
      <div className="learn-main">
        {phase.kind === "loading" && <p className="card muted">Preparing your next lesson…</p>}

        {phase.kind === "error" && (
          <div className="card">
            <p className="error">{phase.message}</p>
            <button onClick={loadLesson}>Try again</button>
          </div>
        )}

        {phase.kind === "done" && (
          <div className="card">
            <h1>You've mastered everything on this map 🎉</h1>
            <p className="muted">Come back later; we'll bring back ideas when they're due for a review.</p>
          </div>
        )}

        {"lesson" in phase && (
          <article className="card lesson">
            <p className="eyebrow">{REASON_LABELS[phase.lesson.reason]}</p>
            <h1>{titles.get(phase.lesson.concept_key)}</h1>
            <p className="explanation">{phase.lesson.explanation}</p>
            <p className="example">
              <strong>Example: </strong>
              {phase.lesson.example}
            </p>
            {phase.lesson.new_terms.length > 0 && (
              <p className="muted small">New terms: {phase.lesson.new_terms.join(", ")}</p>
            )}

            <form onSubmit={submit} className="answer-form">
              <label htmlFor="answer">
                <strong>Check your understanding:</strong> {phase.lesson.check_question}
              </label>
              <textarea
                id="answer"
                rows={4}
                value={answer}
                onChange={(e) => setAnswer(e.target.value)}
                placeholder="Answer in your own words…"
                disabled={phase.kind !== "lesson"}
              />
              {phase.kind === "lesson" && (
                <button type="submit" disabled={!answer.trim()}>
                  Check my answer
                </button>
              )}
              {phase.kind === "grading" && <p className="muted">Checking your answer…</p>}
            </form>

            {phase.kind === "feedback" && (
              <div className={`feedback ${phase.result.mastered ? "good" : ""}`}>
                {phase.result.mastered && (
                  <p>
                    <strong>Mastered!</strong> You can build on this now.
                  </p>
                )}
                {!phase.result.mastered && (
                  <p className="small">
                    Progress on this idea: {Math.round(phase.result.mastery * 100)}% (we'll come
                    back to it until it sticks)
                  </p>
                )}
                <p>{phase.result.feedback}</p>
                {phase.result.misconceptions.length > 0 && (
                  <ul>
                    {phase.result.misconceptions.map((m) => (
                      <li key={m}>{m}</li>
                    ))}
                  </ul>
                )}
                <button onClick={loadLesson}>Continue</button>
              </div>
            )}
          </article>
        )}

        <AskQuestion curriculumId={curriculum.id} />
      </div>
    </div>
  );
}
