import { useCallback, useEffect, useState } from "react";

import { api, type Curriculum } from "../api";

const POLL_MS = 800; // while the map is drawn, new concepts appear about this often

/** A map, loaded once and polled while it's being drawn (review A7). */
export function useCurriculum(id: string) {
  const [curriculum, setCurriculum] = useState<Curriculum | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setCurriculum(await api.getCurriculum(id));
    } catch (err) {
      setError((err as Error).message);
    }
  }, [id]);

  useEffect(() => {
    let current = true;
    api.getCurriculum(id).then(
      (loaded) => current && setCurriculum(loaded),
      (err: Error) => current && setError(err.message),
    );
    return () => {
      current = false;
    };
  }, [id]);

  const generating = curriculum?.status === "generating";
  useEffect(() => {
    if (!generating) return;
    const timer = setInterval(refresh, POLL_MS);
    return () => clearInterval(timer);
  }, [generating, refresh]);

  return { curriculum, setCurriculum, error, refresh };
}
