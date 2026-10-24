import { describe, expect, it } from "vitest";

import { IDLE_LIMIT_MS, SIGN_IN_LIMIT_MS, sessionEnd } from "./session";

const NOW = Date.UTC(2026, 9, 24, 12);

describe("sessionEnd", () => {
  it("keeps a sign-in that's recent and in use", () => {
    expect(sessionEnd({ now: NOW, lastUsed: NOW - 1000, signedInAt: NOW - 1000 })).toBeNull();
  });

  it("ends one left alone for more than a week", () => {
    const state = { now: NOW, signedInAt: NOW - IDLE_LIMIT_MS - 1 };
    expect(sessionEnd({ ...state, lastUsed: NOW - IDLE_LIMIT_MS })).toBeNull();
    expect(sessionEnd({ ...state, lastUsed: NOW - IDLE_LIMIT_MS - 1 })).toBe("idle");
  });

  it("ends one from more than two weeks ago, however much it's used", () => {
    expect(sessionEnd({ now: NOW, lastUsed: NOW, signedInAt: NOW - SIGN_IN_LIMIT_MS })).toBeNull();
    expect(sessionEnd({ now: NOW, lastUsed: NOW, signedInAt: NOW - SIGN_IN_LIMIT_MS - 1 })).toBe(
      "too_old",
    );
  });

  it("doesn't call a sign-in idle before a last-used time is recorded", () => {
    expect(sessionEnd({ now: NOW, lastUsed: null, signedInAt: null })).toBeNull();
  });
});
