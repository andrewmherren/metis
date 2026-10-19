import { describe, expect, it } from "vitest";

import { parseIds } from "./FeedbackReview";

describe("parseIds", () => {
  it("reads ids however they were pasted", () => {
    expect(parseIds("3, 5, 9")).toEqual([3, 5, 9]);
    expect(parseIds("id\n12\n7\n12\n")).toEqual([12, 7]);
    expect(parseIds("#4; note 0")).toEqual([4]);
    expect(parseIds("")).toEqual([]);
  });
});
