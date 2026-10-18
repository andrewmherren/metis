import { describe, expect, it } from "vitest";

import type { Message } from "../api";
import { arrange } from "./conversation";

const tutor = (text: string, mode: Message["mode"] = "answer"): Message => ({ role: "tutor", text, mode });
const learner = (text: string, mode: Message["mode"] = "answer"): Message => ({
  role: "learner",
  text,
  mode,
});

describe("arrange (TECH_SPEC D25)", () => {
  it("holds back an unanswered check question", () => {
    const { shown, waiting } = arrange([tutor("Q1")]);
    expect(shown).toEqual([]);
    expect(waiting?.text).toBe("Q1");
  });

  it("shows questions asked meanwhile before the waiting check question", () => {
    const { shown, waiting } = arrange([tutor("Q1"), learner("why?", "ask"), tutor("because", "ask")]);
    expect(shown.map((m) => m.text)).toEqual(["why?", "because"]);
    expect(waiting?.text).toBe("Q1");
  });

  it("puts the question back right before the answer to it", () => {
    const { shown, waiting } = arrange([
      tutor("Q1"),
      learner("why?", "ask"),
      tutor("because", "ask"),
      learner("A1"),
      tutor("Good feedback"),
      tutor("Q2"),
    ]);
    expect(shown.map((m) => m.text)).toEqual(["why?", "because", "Q1", "A1", "Good feedback"]);
    expect(waiting?.text).toBe("Q2");
  });

  it("keeps feedback in place when no question is open (a passed lesson)", () => {
    const { shown, waiting } = arrange(
      [tutor("Q1"), learner("A1"), tutor("Well done"), learner("why?", "ask"), tutor("because", "ask")],
      false,
    );
    expect(shown.map((m) => m.text)).toEqual(["Q1", "A1", "Well done", "why?", "because"]);
    expect(waiting).toBeNull();
  });
});
