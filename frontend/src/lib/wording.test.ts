import { describe, expect, it } from "vitest";

import { ago, andList, lessons, longDate, upNextText, whenNext } from "./wording";

const titles = new Map([
  ["a", "Emergency fund"],
  ["b", "Index funds"],
]);

describe("upNextText (TECH_SPEC D25)", () => {
  it("names the next idea and what kind of step it is", () => {
    expect(
      upNextText({ kind: "lesson", concept_key: "a", reason: "new", options: [] }, titles),
    ).toBe("Emergency fund");
    expect(
      upNextText({ kind: "lesson", concept_key: "a", reason: "retrieval", options: [] }, titles),
    ).toBe("Emergency fund (a quick review, a little early)");
  });

  it("lists the directions at a fork, and says when the map is done", () => {
    expect(
      upNextText({ kind: "choice", concept_key: null, reason: null, options: ["a", "b"] }, titles),
    ).toBe("you choose a direction (Emergency fund or Index funds)");
    expect(
      upNextText({ kind: "done", concept_key: null, reason: null, options: [] }, titles),
    ).toMatch(/covered the map/);
  });
});

describe("lessons", () => {
  it("pluralizes", () => {
    expect(lessons(1)).toBe("1 lesson");
    expect(lessons(3)).toBe("3 lessons");
  });
});

describe("ago (TECH_SPEC D39)", () => {
  const now = new Date("2026-10-18T12:00:00Z");
  it("says how long since, in plain words", () => {
    expect(ago("2026-10-18T11:59:30Z", now)).toBe("just now");
    expect(ago("2026-10-18T11:55:00Z", now)).toBe("5 minutes ago");
    expect(ago("2026-10-18T09:00:00Z", now)).toBe("3 hours ago");
    expect(ago("2026-10-17T10:00:00Z", now)).toBe("yesterday");
    expect(ago("2026-10-08T12:00:00Z", now)).toBe("10 days ago");
    expect(ago("2026-09-20T12:00:00Z", now)).toBe("4 weeks ago");
  });
});

describe("longDate", () => {
  it("names the day itself, wherever the learner is", () => {
    // Parsed as UTC midnight, it would be October 19 anywhere west of Greenwich.
    expect(longDate("2026-10-20")).toBe("October 20, 2026");
  });

  it("leaves anything else as it is", () => {
    expect(longDate("soon")).toBe("soon");
  });
});

describe("andList", () => {
  it("joins names as a sentence would", () => {
    expect(andList([])).toBe("");
    expect(andList(["Terms"])).toBe("Terms");
    expect(andList(["Terms", "Privacy Policy"])).toBe("Terms and Privacy Policy");
    expect(andList(["a", "b", "c"])).toBe("a, b and c");
  });
});

describe("whenNext", () => {
  const now = new Date(2026, 9, 21, 15, 0); // a Wednesday afternoon
  it("says later today, tomorrow, a weekday, then a date", () => {
    expect(whenNext(new Date(2026, 9, 21, 18, 0), now)).toBe("later today");
    expect(whenNext(new Date(2026, 9, 22, 0, 0), now)).toBe("tomorrow");
    expect(whenNext(new Date(2026, 9, 24, 9, 0), now)).toMatch(/^on \S+day$/);
    expect(whenNext(new Date(2026, 10, 3, 9, 0), now)).toMatch(/^on /);
    expect(whenNext(new Date(2026, 9, 20, 9, 0), now)).toBe("later today"); // already due
  });
});
