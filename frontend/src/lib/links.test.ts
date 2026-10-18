import { describe, expect, it } from "vitest";

import { safeHref } from "./links";

describe("safeHref (review S15)", () => {
  it("keeps web addresses and drops everything else", () => {
    expect(safeHref("https://example.org/a")).toBe("https://example.org/a");
    expect(safeHref("javascript:alert(1)")).toBeUndefined();
    expect(safeHref("data:text/html,hi")).toBeUndefined();
    expect(safeHref("not a url")).toBeUndefined();
  });
});
