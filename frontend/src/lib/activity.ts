// When a minute counts as active use (TECH_SPEC D70; hooks/useActivityHeartbeat.ts).

/** Reading a long lesson needs no clicks, so a few quiet minutes still count. */
export const QUIET_MS = 5 * 60_000;

export interface PageState {
  visible: boolean; // the tab is showing
  focused: boolean; // and it's the window in use
  sinceLastSign: number; // ms since a click, key, scroll or touch
}

/** In front of the learner, and they've done something in the last few minutes. */
export function isActive(state: PageState): boolean {
  return state.visible && state.focused && state.sinceLastSign <= QUIET_MS;
}
