import { useEffect, useState } from "react";
import { Link } from "react-router";

import type { Curriculum } from "../api";
import { type Phase, useLearnFlow } from "../hooks/useLearnFlow";
import { useDevOptions } from "../lib/devOptions";
import { mapName, REASON_LABELS, upNextText, whenNext } from "../lib/wording";
import AccountMenu from "./AccountMenu";
import AskQuestion from "./AskQuestion";
import AssessmentPanel from "./AssessmentPanel";
import { FeedbackLink } from "./FeedbackButton";
import ChoicePanel from "./learn/ChoicePanel";
import LessonPanel from "./learn/LessonPanel";
import MapPanel from "./learn/MapPanel";
import RevisitPanel from "./learn/RevisitPanel";
import "../styles/learn.css";

type Layout = "chat" | "map";

// On a phone the map column is a drawer and the conversation has the screen (TECH_SPEC D64);
// the same width as the stylesheet's (styles/learn.css).
const PHONE = "(max-width: 900px)";

// Two layouts: the conversation in focus while learning, the map in focus when choosing
// where to go. The learner can flip it; their choice lasts for the current step.
const DEFAULT_LAYOUT: Record<Phase["kind"], Layout> = {
  loading: "chat",
  lesson: "chat",
  revisit: "chat",
  assessment: "chat",
  error: "chat",
  choice: "map",
  rest: "map",
  done: "map",
};

interface Props {
  curriculum: Curriculum;
  onProgress: () => void;
  startWithAssessment?: boolean;
}

/** Learning on one map: the map beside whatever step the learner is on. */
export default function LearnView({ curriculum, onProgress, startWithAssessment }: Props) {
  const flow = useLearnFlow(curriculum, onProgress, startWithAssessment);
  const devOptions = useDevOptions();
  const { phase } = flow;
  const [layoutChoice, setLayoutChoice] = useState<{ kind: Phase["kind"]; layout: Layout }>();
  const layout =
    layoutChoice?.kind === phase.kind ? layoutChoice.layout : DEFAULT_LAYOUT[phase.kind];
  const titles = new Map(curriculum.concepts.map((c) => [c.key, c.title]));
  const [drawer, setDrawer] = useState(false);

  useEffect(() => {
    if (!drawer) return;
    const wide = window.matchMedia(PHONE);
    const close = () => setDrawer(false);
    const escape = (e: KeyboardEvent) => e.key === "Escape" && close();
    wide.addEventListener("change", close); // turned to a wide screen: no drawer there
    window.addEventListener("keydown", escape);
    return () => {
      wide.removeEventListener("change", close);
      window.removeEventListener("keydown", escape);
    };
  }, [drawer]);

  // Whatever is chosen in the drawer happens in the conversation: close it to show that.
  function fromDrawer<A extends unknown[]>(action: (...args: A) => void) {
    return (...args: A) => {
      setDrawer(false);
      action(...args);
    };
  }

  const lessonPhase = phase.kind === "lesson" ? phase : null;
  const revisitPhase = phase.kind === "revisit" ? phase : null;
  const currentKey =
    (lessonPhase ?? revisitPhase)?.lesson.concept_key ?? curriculum.current_concept;
  const upNext = lessonPhase && !lessonPhase.lesson.finished ? lessonPhase.lesson.up_next : null;
  const nextKey = upNext?.kind === "lesson" ? (upNext.concept_key ?? null) : null;
  const nextHint = upNext ? upNextText(upNext, titles) : undefined;
  const highlightKey =
    phase.kind === "choice"
      ? (flow.hoveredOption ?? (flow.showSuggestion ? phase.suggested : null))
      : flow.pointAt;

  const heading = barHeading(phase, titles, mapName(curriculum));

  return (
    <div className={`learn layout-${layout}`}>
      <div className="learn-bar">
        <button
          type="button"
          className="secondary icon"
          onClick={() => setDrawer(true)}
          aria-expanded={drawer}
          aria-controls="learn-side"
          aria-label="Map and course tools"
        >
          ☰
        </button>
        <div className="learn-bar-title">
          {heading.eyebrow && <span className="eyebrow">{heading.eyebrow}</span>}
          <span className="learn-bar-heading">{heading.title}</span>
        </div>
        {/* On the main screen, not in the drawer (learner feedback). */}
        <FeedbackLink />
        <AccountMenu compact />
      </div>

      <div
        id="learn-side"
        className={`learn-side ${drawer ? "open" : ""}`}
        aria-label="Map and course tools"
      >
        <div className="learn-side-bar">
          <button type="button" className="secondary" onClick={() => setDrawer(false)}>
            Close ✕
          </button>
        </div>
        <MapPanel
          curriculum={curriculum}
          mapInFocus={layout === "map"}
          onToggleLayout={() =>
            setLayoutChoice({ kind: phase.kind, layout: layout === "chat" ? "map" : "chat" })
          }
          assessing={phase.kind === "assessment"}
          onAssess={fromDrawer(flow.startAssessment)}
          onSettingsChanged={onProgress}
          currentKey={currentKey}
          highlightKey={highlightKey}
          nextKey={nextKey}
          nextHint={nextHint}
          onPointAt={flow.setPointAt}
          onSelect={fromDrawer(flow.selectConcept)}
          gaugeRefreshKey={flow.activity}
          graphView={devOptions.graphView}
        />
      </div>
      {drawer && <div className="learn-backdrop" onClick={() => setDrawer(false)} aria-hidden />}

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
              flow.loadNext();
            }}
            onCancel={flow.loadNext}
          />
        )}

        {phase.kind === "error" && (
          <div className="card">
            <p className="error">{phase.message}</p>
            <button onClick={flow.loadNext}>Try again</button>
          </div>
        )}

        {phase.kind === "rest" && (
          <div className="card">
            <h1>{phase.limitReached ? "That's today's reviews done" : "All caught up"}</h1>
            <p className="muted">
              {phase.limitReached
                ? "You've reached this course's daily review limit, and there's nothing new to learn right now."
                : "You've learned everything on this map for now."}{" "}
              {phase.nextAt && `More ${whenNext(phase.nextAt)}.`} Change how reviews come in ⚙
              Settings, or pick up <Link to="/courses">another course</Link>.
            </p>
          </div>
        )}

        {phase.kind === "done" && (
          <div className="card">
            <h1>You've learned everything on this map 🎉</h1>
            <p className="muted">
              Come back later; we'll bring ideas back when they're due for a review.
            </p>
          </div>
        )}

        {phase.kind === "choice" && (
          <ChoicePanel
            options={phase.options}
            suggested={phase.suggested}
            reason={phase.reason}
            titles={titles}
            showSuggestion={flow.showSuggestion}
            onSuggest={flow.suggest}
            onHover={flow.setHoveredOption}
            onChoose={flow.choose}
          />
        )}

        {revisitPhase && (
          <RevisitPanel
            lesson={revisitPhase.lesson}
            earlier={revisitPhase.earlier}
            titles={titles}
            onQuiz={() => flow.practiceKey(revisitPhase.lesson.concept_key)}
            onBack={flow.loadNext}
            onReply={flow.replied}
          />
        )}

        {lessonPhase && (
          <LessonPanel
            lesson={lessonPhase.lesson}
            result={lessonPhase.result}
            curriculum={curriculum}
            titles={titles}
            nextHint={nextHint}
            onGap={flow.selectKey}
            onAdvance={() => flow.advance(lessonPhase.lesson.id)}
            onMoveOn={() => flow.moveOn(lessonPhase.lesson.concept_key)}
            onPointAtNext={(pointing) => flow.setPointAt(pointing ? nextKey : null)}
            onReply={flow.replied}
            onContinue={flow.loadNext}
          />
        )}

        {!lessonPhase && phase.kind !== "assessment" && (
          <AskQuestion curriculumId={curriculum.id} />
        )}
      </div>
    </div>
  );
}

/** What the phone's top bar says: the idea being learned, or the step the learner is on. */
function barHeading(
  phase: Phase,
  titles: Map<string, string>,
  course: string,
): { eyebrow?: string; title: string } {
  switch (phase.kind) {
    case "lesson":
      return {
        eyebrow: REASON_LABELS[phase.lesson.reason],
        title: titles.get(phase.lesson.concept_key) ?? course,
      };
    case "revisit":
      return { eyebrow: "Looking back", title: titles.get(phase.lesson.concept_key) ?? course };
    case "assessment":
      return { eyebrow: "Brief assessment", title: course };
    case "choice":
      return { eyebrow: course, title: "Choose what's next" };
    case "rest":
      return {
        eyebrow: course,
        title: phase.limitReached ? "Reviews done for today" : "All caught up",
      };
    case "done":
      return { eyebrow: course, title: "Everything learned" };
    default:
      return { title: course };
  }
}
