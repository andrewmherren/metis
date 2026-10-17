// What the UI is doing right now, attached to dev notes so odd behavior can be traced
// (TECH_SPEC D20). Components update it as they go; nothing else reads it.

export interface DevContext {
  curriculumId?: string;
  lessonId?: string;
  phase?: string;
  lastAction?: string;
}

const context: DevContext = {};

export function setDevContext(patch: DevContext): void {
  Object.assign(context, patch);
}

export function devContext(): DevContext {
  return { ...context };
}
