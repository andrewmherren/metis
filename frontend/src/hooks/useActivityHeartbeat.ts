import { useEffect } from "react";

import { api } from "../api";
import { isActive } from "../lib/activity";

const EVERY_MS = 60_000;
const SIGNS_OF_LIFE = ["pointerdown", "keydown", "scroll", "touchstart"] as const;

/**
 * Minutes of active use, for the engagement charts (TECH_SPEC D70). Once a minute, while the
 * app is in front of the learner and they've done something recently (lib/activity), tells
 * the API to count a minute. Nothing about what they did is sent. `enabled` once there's a
 * learner who has agreed to the terms; a visitor has nothing to count.
 */
export function useActivityHeartbeat(enabled: boolean): void {
  useEffect(() => {
    if (!enabled) return;
    let lastSign = Date.now(); // opening the app counts
    const noticed = () => {
      lastSign = Date.now();
    };
    SIGNS_OF_LIFE.forEach((name) =>
      window.addEventListener(name, noticed, { passive: true, capture: true }),
    );
    const timer = window.setInterval(() => {
      const state = {
        visible: document.visibilityState === "visible",
        focused: document.hasFocus(),
        sinceLastSign: Date.now() - lastSign,
      };
      if (isActive(state)) void api.activity().catch(() => undefined); // only a count
    }, EVERY_MS);
    return () => {
      window.clearInterval(timer);
      SIGNS_OF_LIFE.forEach((name) => window.removeEventListener(name, noticed, true));
    };
  }, [enabled]);
}
