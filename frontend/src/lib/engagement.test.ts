import { describe, expect, it } from "vitest";

import { change, growthWord, minutes, percent, shortDay } from "./engagement";

describe("change", () => {
  it("says how a figure moved, or nothing when there was nothing before", () => {
    expect(change(12, 10)).toEqual({ text: "+20%", direction: "up" });
    expect(change(9, 10)).toEqual({ text: "−10%", direction: "down" });
    expect(change(10, 10)).toEqual({ text: "no change", direction: "flat" });
    expect(change(5, 0)).toBeNull();
  });
});

describe("formatting", () => {
  it("writes percentages, minutes and days", () => {
    expect(percent(0.256)).toBe("26%");
    expect(percent(null)).toBe("–");
    expect(minutes(44.6)).toBe("45 min");
    expect(minutes(65)).toBe("1 h 5 min");
    expect(minutes(120)).toBe("2 h");
    expect(shortDay("2026-03-03")).toBe("Mar 3");
  });

  it("puts the quick ratio in words", () => {
    expect(growthWord(1.8)).toBe("growing");
    expect(growthWord(0.5)).toBe("shrinking");
    expect(growthWord(1)).toBe("holding steady");
    expect(growthWord(null)).toBe("nobody lost");
  });
});
