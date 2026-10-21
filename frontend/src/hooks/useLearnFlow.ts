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

/** What the learn view is showing. The backend decides each step; this follows it. */
export type Phase =
  | { kind: "loading"; message: string }
  | { kind: "lesson"; lesson: Lesson; result: ReplyResult | null }
  | { kind: "revisit"; lesson: Lesson; earlier: PastSession[] } // a learned concept, looked back on
  | { kind: "choice"; options: Concept[]; suggested: string | null; reason: string | null }
  | { kind: "assessment" }
  | { kind: "rest"; limitReached: boolean; nextAt: string | null } // nothing to do for now (D73)
  | { kind: "done" }
  | { kind: "error"; message: string };

/**
 * The learning flow for one map (review A7): which step is showing, and every way the
 * learner moves between steps. Also the hover and suggestion state, which belongs to a
 * step and resets when the step changes.
 */
export function useLearnFlow(
  curriculum: Curriculum,
  onProgress: () => void,
  startWithAssessment = false,
) {
  const [phase, setPhaseState] = useState<Phase>(() =>
    startWithAssessment ? { kind: "assessment" } : { kind: "loading", message: "Getting ready…" },
  );
  const [hoveredOption, setHoveredOption] = useState<string | null>(null); // a branch option
  const [showSuggestion, setShowSuggestion] = useState(false); // "Suggest a path"
  const [pointAt, setPointAt] = useState<string | null>(null); // hovered "where next"
  const [activity, setActivity] = useState(0); // bumps after each answer: re-read the gauge

  const setPhase = useCallback((next: Phase) => {
    setPhaseState(next);
    setShowSuggestion(false);
    setPointAt(null);
  }, []);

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
      else if (step.kind === "rest")
        setPhase({ kind: "rest", limitReached: step.limit_reached, nextAt: step.next_at ?? null });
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

  // Load once (the page keys the view by curriculum); later steps are driven by the learner.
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

  // What feedback notes say the learner was looking at (TECH_SPEC D29).
  useEffect(() => {
    setDevContext({
      curriculumId: curriculum.id,
      lessonId: phase.kind === "lesson" ? phase.lesson.id : undefined,
      phase: phase.kind === "lesson" && phase.lesson.finished ? "lesson (finished)" : phase.kind,
    });
  }, [curriculum.id, phase]);

  /** Start at a concept: learn it, or (if already learned) a practice check. */
  function practice(concept: Concept) {
    run(`Getting “${concept.title}” ready…`, () => api.startAt(curriculum.id, concept.key));
  }

  // A learned concept opens as the learner left it: its lesson, conversation and reviews.
  // Never taught here (passed by a check)? Then a practice check.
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

  function selectConcept(clicked: Concept) {
    setDevContext({ lastAction: `clicked ${clicked.key} (${clicked.status})` });
    if (clicked.status === "passed") void revisit(clicked);
    else practice(clicked);
  }

  function byKey(key: string, then: (found: Concept) => void) {
    const found = curriculum.concepts.find((c) => c.key === key);
    if (found) then(found);
  }

  return {
    phase,
    activity,
    hoveredOption,
    setHoveredOption,
    showSuggestion,
    suggest: () => setShowSuggestion(true),
    pointAt,
    setPointAt,
    loadNext,
    selectConcept,
    selectKey: (key: string) => byKey(key, selectConcept),
    practiceKey: (key: string) => byKey(key, practice),
    choose(option: Concept) {
      run(`Getting “${option.title}” ready…`, () => api.choose(curriculum.id, option.key));
    },
    async moveOn(key: string) {
      await api.moveOn(curriculum.id, key);
      loadNext();
    },
    advance(lessonId: string) {
      setDevContext({ lastAction: "advanced" });
      run("Preparing your next step…", () => api.advance(lessonId));
    },
    startAssessment: () => setPhase({ kind: "assessment" }),
    /** A reply in the lesson: the lesson as it now stands. */
    replied(result: ReplyResult) {
      setActivity((n) => n + 1);
      if (phase.kind === "lesson") setPhase({ ...phase, lesson: result.lesson, result });
      else if (phase.kind === "revisit") setPhase({ ...phase, lesson: result.lesson });
      if (result.round_done) onProgress();
    },
  };
}

export type LearnFlow = ReturnType<typeof useLearnFlow>;
