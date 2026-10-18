import { useState } from "react";

import { useAccount } from "../account";
import type { Curriculum } from "../api";
import { type Phase, useLearnFlow } from "../hooks/useLearnFlow";
import { useDevOptions } from "../lib/devOptions";
import { upNextText } from "../lib/wording";
import AskQuestion from "./AskQuestion";
import AssessmentPanel from "./AssessmentPanel";
import ChoicePanel from "./learn/ChoicePanel";
import LessonPanel from "./learn/LessonPanel";
import MapPanel from "./learn/MapPanel";
import RevisitPanel from "./learn/RevisitPanel";
import "../styles/learn.css";

type Layout = "chat" | "map";

// Two layouts: the conversation in focus while learning, the map in focus when choosing
// where to go. The learner can flip it; their choice lasts for the current step.
const DEFAULT_LAYOUT: Record<Phase["kind"], Layout> = {
  loading: "chat",
  lesson: "chat",
  revisit: "chat",
  assessment: "chat",
  error: "chat",
  choice: "map",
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
  const account = useAccount();
  const [devOptions] = useDevOptions(Boolean(account.me?.is_admin));
  const { phase } = flow;
  const [layoutChoice, setLayoutChoice] = useState<{ kind: Phase["kind"]; layout: Layout }>();
  const layout =
    layoutChoice?.kind === phase.kind ? layoutChoice.layout : DEFAULT_LAYOUT[phase.kind];
  const titles = new Map(curriculum.concepts.map((c) => [c.key, c.title]));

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

  return (
    <div className={`learn layout-${layout}`}>
      <MapPanel
        curriculum={curriculum}
        mapInFocus={layout === "map"}
        onToggleLayout={() =>
          setLayoutChoice({ kind: phase.kind, layout: layout === "chat" ? "map" : "chat" })
        }
        assessing={phase.kind === "assessment"}
        onAssess={flow.startAssessment}
        onSettingsChanged={onProgress}
        currentKey={currentKey}
        highlightKey={highlightKey}
        nextKey={nextKey}
        nextHint={nextHint}
        onPointAt={flow.setPointAt}
        onSelect={flow.selectConcept}
        gaugeRefreshKey={flow.activity}
        mapView={devOptions.mapView}
      />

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
