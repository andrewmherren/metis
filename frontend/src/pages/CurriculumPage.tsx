import { useCallback, useEffect, useState } from "react";
import { useParams } from "react-router";

import { api, type Curriculum } from "../api";
import LearnView from "../components/LearnView";
import MapReview from "../components/MapReview";

export default function CurriculumPage() {
  const { id } = useParams<{ id: string }>();
  const [curriculum, setCurriculum] = useState<Curriculum | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setCurriculum(await api.getCurriculum(id!));
    } catch (err) {
      setError((err as Error).message);
    }
  }, [id]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  if (error) return <p className="error">{error}</p>;
  if (!curriculum) return <p className="muted">Loading…</p>;
  if (curriculum.status === "draft") {
    return <MapReview curriculum={curriculum} onApproved={setCurriculum} />;
  }
  return <LearnView curriculum={curriculum} onProgress={refresh} />;
}
