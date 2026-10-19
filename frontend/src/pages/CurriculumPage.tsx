import { useState } from "react";
import { useNavigate, useParams } from "react-router";

import { api } from "../api";
import ConceptMap from "../components/graph/ConceptMap";
import LearnView from "../components/LearnView";
import MapReview from "../components/MapReview";
import { useCurriculum } from "../hooks/useCurriculum";
import { useDevOptions } from "../lib/devOptions";
import { mapName } from "../lib/wording";

export default function CurriculumPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { curriculum, setCurriculum, error, refresh } = useCurriculum(id!);
  const [assessFirst, setAssessFirst] = useState(false);
  const { graphView } = useDevOptions(); // how the map is drawn while it's made (D63)

  if (error) return <p className="error">{error}</p>;
  if (!curriculum) return <p className="muted">Loading…</p>;

  if (curriculum.status === "generating" || curriculum.status === "failed") {
    return (
      <div className="card">
        <h1 title={curriculum.topic}>Your map: {mapName(curriculum)}</h1>
        {curriculum.status === "generating" ? (
          <p className="muted status-line">
            <span className="spinner" aria-hidden /> Mapping out the subject…{" "}
            {curriculum.concepts.length > 0 && `${curriculum.concepts.length} ideas so far`}
          </p>
        ) : (
          <>
            <p className="error">We couldn't build this map. {curriculum.error}</p>
            <button
              onClick={async () => {
                await api.deleteCurriculum(curriculum.id);
                const fresh = await api.createCurriculum(curriculum.topic);
                navigate(`/learn/${fresh.id}`);
              }}
            >
              Try again
            </button>
          </>
        )}
        <ConceptMap concepts={curriculum.concepts} height={460} view={graphView} />
      </div>
    );
  }
  if (curriculum.status === "draft") {
    return (
      <MapReview
        curriculum={curriculum}
        onApproved={(approved, assess) => {
          setAssessFirst(assess);
          setCurriculum(approved);
        }}
      />
    );
  }
  return (
    <LearnView
      key={curriculum.id}
      curriculum={curriculum}
      onProgress={refresh}
      startWithAssessment={assessFirst}
    />
  );
}
