import { useCallback, useState } from "react";

import type { MapView } from "../components/ConceptGraph";

/**
 * Options for trying alternatives before choosing one (feedback #8): admins only, kept in
 * this browser. Add a field here, a control in the admin dashboard's Dev options, and read
 * it where it applies.
 */
export interface DevOptions {
  mapView: MapView;
}

const KEY = "devOptions";
const DEFAULTS: DevOptions = { mapView: "focus" }; // "Follow my place" (feedback note)

function load(): DevOptions {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) ?? "{}") };
  } catch {
    return DEFAULTS;
  }
}

/** The dev options in force: the defaults for anyone but an admin. */
export function useDevOptions(isAdmin: boolean): [DevOptions, (patch: Partial<DevOptions>) => void] {
  const [options, setOptions] = useState(load);
  const update = useCallback((patch: Partial<DevOptions>) => {
    setOptions((current) => {
      const next = { ...current, ...patch };
      try {
        localStorage.setItem(KEY, JSON.stringify(next));
      } catch {
        // private window: the choice lasts for this page only
      }
      return next;
    });
  }, []);
  return [isAdmin ? options : DEFAULTS, update];
}
