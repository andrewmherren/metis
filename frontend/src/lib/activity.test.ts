import { describe, expect, it } from "vitest";

import { isActive, QUIET_MS } from "./activity";

describe("isActive", () => {
  const using = { visible: true, focused: true, sinceLastSign: 1000 };

  it("counts a minute while the app is in front of the learner and in use", () => {
    expect(isActive(using)).toBe(true);
    expect(isActive({ ...using, sinceLastSign: QUIET_MS })).toBe(true); // reading
  });

  it("doesn't count a hidden tab, another window, or a long silence", () => {
    expect(isActive({ ...using, visible: false })).toBe(false);
    expect(isActive({ ...using, focused: false })).toBe(false);
    expect(isActive({ ...using, sinceLastSign: QUIET_MS + 1 })).toBe(false);
  });
});
