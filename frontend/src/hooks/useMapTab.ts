import { useState } from "react";

/** A course's map tab (TECH_SPEC D63): the outline, or the graph. */
export type MapTab = "outline" | "graph";

const DEFAULT_TAB: MapTab = "outline";
const key = (curriculumId: string) => `map-tab:${curriculumId}`;

/**
 * The tab each course was left on, remembered in this browser: a convenience, so it's fine
 * that it doesn't follow the learner to another device. Storage can be missing or refuse
 * (private windows, blocked site data); then every course opens on the default.
 */
export function useMapTab(curriculumId: string): [MapTab, (tab: MapTab) => void] {
  const [state, setState] = useState(() => ({ id: curriculumId, tab: saved(curriculumId) }));
  if (state.id !== curriculumId) {
    // Another course in the same panel: its own tab (React's "adjust state while rendering").
    setState({ id: curriculumId, tab: saved(curriculumId) });
  }

  function choose(tab: MapTab) {
    setState({ id: curriculumId, tab });
    try {
      localStorage.setItem(key(curriculumId), tab);
    } catch {
      // not remembered; the choice still holds for this visit
    }
  }

  return [state.id === curriculumId ? state.tab : saved(curriculumId), choose];
}

function saved(curriculumId: string): MapTab {
  try {
    const tab = localStorage.getItem(key(curriculumId));
    return tab === "graph" || tab === "outline" ? tab : DEFAULT_TAB;
  } catch {
    return DEFAULT_TAB;
  }
}
