import type { Concept } from "../../api";

/**
 * Every way of drawing the map takes the same props (TECH_SPEC D58), so the learn view can
 * show whichever one the learner chose in Dev settings without knowing which it is.
 */
export interface MapViewProps {
  concepts: Concept[];
  currentKey?: string | null; // the idea being learned now
  nextKey?: string | null; // where "Next lesson" leads (TECH_SPEC D25)
  // An idea to point out (a branch option being hovered): its branch stays bright.
  highlightKey?: string | null;
  onSelect?: (concept: Concept) => void;
  height?: number; // fixed height; omit to fill the parent's
}

/** The views, by the name Dev settings stores (backend app/accounts/dev_options.py). */
export type MapViewName = "fit" | "focus" | "layers" | "outline";
