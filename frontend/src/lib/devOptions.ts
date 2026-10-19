import { useAccount } from "../account";
import type { MapViewName } from "../components/graph/types";

/**
 * Dev settings in force (TECH_SPEC D57): saved on the account, for those the dev_settings
 * feature flag is on for; everyone else gets the defaults. Changed on the Account page.
 */
export interface DevOptions {
  mapView: MapViewName;
}

const DEFAULTS: DevOptions = { mapView: "focus" }; // "Follow my place" (feedback note)

export function useDevOptions(): DevOptions {
  const saved = useAccount().me?.dev_options;
  return saved ? { mapView: saved.map_view as MapViewName } : DEFAULTS;
}
