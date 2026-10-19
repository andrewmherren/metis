import { useState } from "react";

import type { Concept, Curriculum } from "../../api";
import { lessons, mapName } from "../../lib/wording";
import ConceptMap from "../graph/ConceptMap";
import type { GraphView } from "../graph/types";
import { type MapTab, useMapTab } from "../../hooks/useMapTab";
import LoadGauge from "../LoadGauge";
import SettingsFlyout from "../SettingsFlyout";
import AdvisorPanel from "./AdvisorPanel";

interface Props {
  curriculum: Curriculum;
  mapInFocus: boolean; // the bigger panel right now
  onToggleLayout: () => void;
  assessing: boolean;
  onAssess: () => void;
  onSettingsChanged: () => void;
  currentKey: string | null;
  highlightKey: string | null;
  nextKey: string | null; // where "Next lesson" leads
  nextHint?: string;
  onPointAt: (key: string | null) => void;
  onSelect: (concept: Concept) => void;
  gaugeRefreshKey: number;
  graphView: GraphView; // how the Graph tab draws it: the learner's Dev settings (D58, D63)
}

const TABS: [MapTab, string][] = [
  ["outline", "Outline"],
  ["graph", "Graph"],
];

/** The map side of the learn view: the graph, what's next, the learning gauge. */
export default function MapPanel({
  curriculum,
  mapInFocus,
  onToggleLayout,
  assessing,
  onAssess,
  onSettingsChanged,
  currentKey,
  highlightKey,
  nextKey,
  nextHint,
  onPointAt,
  onSelect,
  gaugeRefreshKey,
  graphView,
}: Props) {
  // The course advisor takes the map's place while it's open (TECH_SPEC D59).
  const [advising, setAdvising] = useState(false);
  // Outline or graph, as this course was left (D63).
  const [tab, setTab] = useMapTab(curriculum.id);
  return (
    <section className="card map-panel">
      <div className="map-header">
        <h2 title={curriculum.topic}>{mapName(curriculum)}</h2>
        <div className="actions">
          <button
            className="secondary icon layout-toggle" // not on a phone: the map's in a drawer
            onClick={onToggleLayout}
            title={mapInFocus ? "Make the conversation bigger" : "Make the map bigger"}
            aria-label={mapInFocus ? "Shrink map" : "Expand map"}
          >
            {mapInFocus ? "⤡" : "⤢"}
          </button>
          <button
            className="secondary"
            onClick={onAssess}
            disabled={assessing}
            title="A few questions to place you on the map"
          >
            📋 Brief assessment
          </button>
          <button
            className={advising ? "" : "secondary"}
            onClick={() => setAdvising(!advising)}
            aria-pressed={advising}
            title="Ask about the course as a whole"
          >
            {advising ? "🗺 Back to the map" : "💬 Ask about this course"}
          </button>
          <SettingsFlyout curriculum={curriculum} onChanged={onSettingsChanged} />
        </div>
      </div>
      {advising ? (
        <AdvisorPanel
          curriculumId={curriculum.id}
          concepts={curriculum.concepts}
          onSelect={(concept) => {
            setAdvising(false);
            onSelect(concept);
          }}
        />
      ) : (
        <>
          <div className="mode-switch map-tabs" role="tablist" aria-label="Show the map as">
            {TABS.map(([value, label]) => (
              <button
                key={value}
                type="button"
                role="tab"
                aria-selected={tab === value}
                className={tab === value ? "active" : ""}
                onClick={() => setTab(value)}
              >
                {label}
              </button>
            ))}
          </div>
          <ConceptMap
            concepts={curriculum.concepts}
            currentKey={currentKey}
            onSelect={onSelect}
            highlightKey={highlightKey}
            nextKey={nextKey}
            view={tab === "outline" ? "outline" : graphView}
          />
        </>
      )}
      {/* Separate labeled rows, so they don't run together (Drew's ToDo, TECH_SPEC D37). */}
      <div className="map-facts small">
        {nextHint && (
          <div
            className={`map-fact ${nextKey ? "pointable" : ""}`}
            onMouseEnter={() => onPointAt(nextKey)}
            onMouseLeave={() => onPointAt(null)}
          >
            <span className="map-fact-label">
              <span className="next-ring" aria-hidden /> Up next
            </span>
            <span>{nextHint}</span>
          </div>
        )}
        {(curriculum.lessons_to_goal !== null || curriculum.recommended_to_goal !== null) && (
          <div className="map-fact">
            <span className="map-fact-label">Path to your goal</span>
            {curriculum.lessons_to_goal !== null && (
              <span title="The fewest lessons until you learn an idea that serves what you asked about.">
                Shortest: {lessons(curriculum.lessons_to_goal)}
              </span>
            )}
            {curriculum.recommended_to_goal !== null && (
              <span title="Lessons to cover every important idea that serves what you asked about, plus what they build on.">
                Recommended: {lessons(curriculum.recommended_to_goal)}
              </span>
            )}
          </div>
        )}
        <div className="map-fact">
          <LoadGauge refreshKey={gaugeRefreshKey} />
        </div>
        <p className="muted map-hint">
          Click any idea to learn it or start there, or to look back at one you know.
        </p>
      </div>
    </section>
  );
}
