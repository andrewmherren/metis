import type { Concept, Curriculum } from "../../api";
import { lessons, mapName } from "../../lib/wording";
import ConceptGraph from "../ConceptGraph";
import LoadGauge from "../LoadGauge";
import SettingsFlyout from "../SettingsFlyout";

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
}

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
}: Props) {
  return (
    <section className="card map-panel">
      <div className="map-header">
        <h2 title={curriculum.topic}>{mapName(curriculum)}</h2>
        <div className="actions">
          <button
            className="secondary icon"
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
          <SettingsFlyout curriculum={curriculum} onChanged={onSettingsChanged} />
        </div>
      </div>
      <ConceptGraph
        concepts={curriculum.concepts}
        currentKey={currentKey}
        onSelect={onSelect}
        highlightKey={highlightKey}
        nextKey={nextKey}
      />
      <div className="map-info small">
        {nextHint && (
          <p
            className={nextKey ? "pointable" : undefined}
            onMouseEnter={() => onPointAt(nextKey)}
            onMouseLeave={() => onPointAt(null)}
          >
            <span className="next-ring" aria-hidden /> <strong>Up next:</strong> {nextHint}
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
        <LoadGauge refreshKey={gaugeRefreshKey} />
        <p className="muted">
          Click any idea to learn it or start there, or to look back at one you know.
        </p>
      </div>
    </section>
  );
}
