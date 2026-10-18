import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router";

import { api, type Curriculum } from "../api";
import ConceptGraph from "../components/ConceptGraph";
import LearnView from "../components/LearnView";
import MapReview from "../components/MapReview";

const POLL_MS = 800;

export default function CurriculumPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [curriculum, setCurriculum] = useState<Curriculum | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [assessFirst, setAssessFirst] = useState(false);

  const refresh = useCallback(async () => {
    try {
      setCurriculum(await api.getCurriculum(id!));
    } catch (err) {
      setError((err as Error).message);
    }
  }, [id]);

  useEffect(() => {
    let current = true;
    api.getCurriculum(id!).then(
      (loaded) => current && setCurriculum(loaded),
      (err: Error) => current && setError(err.message),
    );
    return () => {
      current = false;
    };
  }, [id]);

  // While the map is being built, poll so new concepts appear as they're generated.
  const generating = curriculum?.status === "generating";
  useEffect(() => {
    if (!generating) return;
    const timer = setInterval(refresh, POLL_MS);
    return () => clearInterval(timer);
  }, [generating, refresh]);

  if (error) return <p className="error">{error}</p>;
  if (!curriculum) return <p className="muted">Loading…</p>;

  if (curriculum.status === "generating" || curriculum.status === "failed") {
    return (
      <div className="card">
        <h1>Your map of {curriculum.topic}</h1>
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
        <ConceptGraph concepts={curriculum.concepts} height={460} />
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
