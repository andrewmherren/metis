import { describe as group, expect, it } from "vitest";

import { describe, MAX_PER_PAGE, Reporter, type ErrorReport } from "./errorReport";

const PAGE = "/learn/abc";

group("describe", () => {
  it("takes the error's name, message and stack", () => {
    const error = new TypeError("x is undefined");
    const report = describe("error", error, PAGE, "abc123");
    expect(report).toMatchObject({ kind: "error", message: "TypeError: x is undefined" });
    expect(report?.page).toBe(PAGE);
    expect(report?.build).toBe("abc123");
  });

  it("copes with things that aren't errors", () => {
    expect(describe("rejection", "nope", PAGE, "dev")?.message).toBe("nope");
    expect(describe("rejection", undefined, PAGE, "dev")?.message).toBe("unknown");
  });

  it("ignores browser extensions and a harmless layout warning", () => {
    const fromExtension = new Error("boom");
    fromExtension.stack = "Error: boom\n at chrome-extension://abc/content.js:1:2";
    expect(describe("error", fromExtension, PAGE, "dev")).toBeNull();
    expect(describe("error", "ResizeObserver loop limit exceeded", PAGE, "dev")).toBeNull();
  });

  it("keeps reports to a size", () => {
    expect(describe("error", "x".repeat(2000), PAGE, "dev")?.message).toHaveLength(500);
  });
});

group("Reporter", () => {
  it("sends each error once, and only a few per page load", () => {
    const sent: ErrorReport[] = [];
    const reporter = new Reporter((r) => sent.push(r));
    const same = describe("error", "same", PAGE, "dev");
    reporter.report(same);
    reporter.report(same);
    expect(sent).toHaveLength(1);
    for (let i = 0; i < 20; i++) reporter.report(describe("error", `error ${i}`, PAGE, "dev"));
    expect(sent).toHaveLength(MAX_PER_PAGE);
  });
});
