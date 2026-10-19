import { useAccount } from "../account";
import type { GraphView } from "../components/graph/types";

/**
 * Dev settings in force (TECH_SPEC D57): saved on the account, for those the dev_settings
 * feature flag is on for; everyone else gets the defaults. Changed on the Dev settings page.
 */
export interface DevOptions {
  graphView: GraphView; // how the map's graph is drawn, wherever it's shown (D63)
}

const DEFAULTS: DevOptions = { graphView: "layers" };

export function useDevOptions(): DevOptions {
  const saved = useAccount().me?.dev_options;
  return saved ? { graphView: saved.map_view as GraphView } : DEFAULTS;
}
