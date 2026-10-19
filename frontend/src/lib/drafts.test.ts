import { beforeEach, describe, expect, it, vi } from "vitest";

import { clearDrafts, loadDraft, saveDraft } from "./drafts";

/** The browser's localStorage, in memory (tests run in Node). */
class MemoryStorage implements Storage {
  private items = new Map<string, string>();
  get length() {
    return this.items.size;
  }
  clear() {
    this.items.clear();
  }
  getItem(key: string) {
    return this.items.get(key) ?? null;
  }
  key(index: number) {
    return [...this.items.keys()][index] ?? null;
  }
  removeItem(key: string) {
    this.items.delete(key);
  }
  setItem(key: string, value: string) {
    this.items.set(key, value);
  }
}

vi.stubGlobal("localStorage", new MemoryStorage());

const DAY = 24 * 60 * 60 * 1000;

describe("drafts", () => {
  beforeEach(() => localStorage.clear());

  it("keeps what was typed until it's sent", () => {
    saveDraft("lesson:1", "half an answer");
    expect(loadDraft("lesson:1")).toBe("half an answer");
    saveDraft("lesson:1", ""); // sent
    expect(loadDraft("lesson:1")).toBe("");
    expect(localStorage.length).toBe(0);
  });

  it("forgets drafts after a few days", () => {
    const then = Date.now();
    saveDraft("lesson:1", "old", then);
    expect(loadDraft("lesson:1", then + 2 * DAY)).toBe("old");
    expect(loadDraft("lesson:1", then + 4 * DAY)).toBe("");
    expect(localStorage.length).toBe(0); // and removes it
  });

  it("clears every draft at sign-out, and nothing else", () => {
    saveDraft("lesson:1", "a");
    saveDraft("advisor:2", "b");
    localStorage.setItem("map-tab:2", "graph");
    clearDrafts();
    expect(loadDraft("lesson:1")).toBe("");
    expect(loadDraft("advisor:2")).toBe("");
    expect(localStorage.getItem("map-tab:2")).toBe("graph");
  });

  it("tidies only expired drafts when asked", () => {
    const then = Date.now();
    saveDraft("lesson:old", "x", then - 5 * DAY);
    saveDraft("lesson:new", "y", then);
    clearDrafts({ expiredOnly: true, now: then });
    expect(loadDraft("lesson:old", then)).toBe("");
    expect(loadDraft("lesson:new", then)).toBe("y");
  });

  it("caps a draft at the API's length limit", () => {
    saveDraft("lesson:1", "x".repeat(9000));
    expect(loadDraft("lesson:1")).toHaveLength(8000);
  });
});
