import { describe, expect, it } from "vitest";

import { emphasis, paragraphs } from "./richText";

describe("paragraphs", () => {
  it("splits on blank lines and keeps single line breaks", () => {
    expect(paragraphs("One.\n\nTwo,\nstill two.\n  \nThree.")).toEqual([
      "One.",
      "Two,\nstill two.",
      "Three.",
    ]);
  });

  it("is one paragraph when the model wrote one block", () => {
    expect(paragraphs("  Just this.  ")).toEqual(["Just this."]);
    expect(paragraphs("")).toEqual([]);
  });
});

describe("emphasis", () => {
  it("finds bold and italic", () => {
    expect(emphasis("high *speed* but **low** torque")).toEqual([
      { text: "high ", style: "plain" },
      { text: "speed", style: "em" },
      { text: " but ", style: "plain" },
      { text: "low", style: "strong" },
      { text: " torque", style: "plain" },
    ]);
  });

  it("leaves math and stray stars alone", () => {
    for (const text of ["2 * 3 * 4", "a* b", "**", "* not *", "x*\ny*"]) {
      expect(emphasis(text)).toEqual([{ text, style: "plain" }]);
    }
  });

  it("keeps citation markers inside emphasis for the caller to link", () => {
    expect(emphasis("*torque [2]*")).toEqual([{ text: "torque [2]", style: "em" }]);
  });

  it("stays fast on hostile input", () => {
    const started = performance.now();
    emphasis("*a".repeat(5000));
    emphasis("**" + "a ".repeat(5000));
    expect(performance.now() - started).toBeLessThan(200);
  });
});
