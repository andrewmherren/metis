import { describe, expect, it } from "vitest";

import { lessons, upNextText } from "./wording";

const titles = new Map([
  ["a", "Emergency fund"],
  ["b", "Index funds"],
]);

describe("upNextText (dev note #203)", () => {
  it("names the next idea and what kind of step it is", () => {
    expect(upNextText({ kind: "lesson", concept_key: "a", reason: "new", options: [] }, titles)).toBe(
      "Emergency fund",
    );
    expect(
      upNextText({ kind: "lesson", concept_key: "a", reason: "retrieval", options: [] }, titles),
    ).toBe("Emergency fund (a quick refresher)");
  });

  it("lists the directions at a fork, and says when the map is done", () => {
    expect(
      upNextText({ kind: "choice", concept_key: null, reason: null, options: ["a", "b"] }, titles),
    ).toBe("you choose a direction (Emergency fund or Index funds)");
    expect(upNextText({ kind: "done", concept_key: null, reason: null, options: [] }, titles)).toMatch(
      /covered the map/,
    );
  });
});

describe("lessons", () => {
  it("pluralizes", () => {
    expect(lessons(1)).toBe("1 lesson");
    expect(lessons(3)).toBe("3 lessons");
  });
});
