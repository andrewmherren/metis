import { describe, expect, it } from "vitest";

import type { Concept } from "../../api";
import { byArea, directPrerequisites } from "./structure";

function concept(key: string, prerequisites: string[] = [], area = "Core"): Concept {
  return { key, title: key, area, prerequisites, summary: "", why_it_matters: "" } as Concept;
}

describe("directPrerequisites", () => {
  it("leaves out links another path already implies", () => {
    const map = [
      concept("a"),
      concept("b", ["a"]),
      concept("c", ["a", "b"]), // a is implied by b
      concept("d", ["a", "c", "x"]), // a and the unknown x drop out
    ];
    const direct = directPrerequisites(map);
    expect(direct.get("b")).toEqual(["a"]);
    expect(direct.get("c")).toEqual(["b"]);
    expect(direct.get("d")).toEqual(["c"]);
  });

  it("keeps two separate routes", () => {
    const direct = directPrerequisites([
      concept("a"),
      concept("b", ["a"]),
      concept("c", ["a"]),
      concept("d", ["b", "c"]),
    ]);
    expect(direct.get("d")).toEqual(["b", "c"]);
  });

  it("never loops on a cycle", () => {
    const direct = directPrerequisites([concept("a", ["b"]), concept("b", ["a"])]);
    expect(direct.size).toBe(2);
  });
});

describe("byArea", () => {
  it("groups in teaching order, areas as they first appear", () => {
    const grouped = byArea([concept("a"), concept("v", [], "Valuation"), concept("b")]);
    expect(grouped.map(([area, list]) => [area, list.map((c) => c.key)])).toEqual([
      ["Core", ["a", "b"]],
      ["Valuation", ["v"]],
    ]);
  });
});
