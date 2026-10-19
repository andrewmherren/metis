import type { Concept } from "../../api";

/**
 * The map's shape, for drawing it (TECH_SPEC D58). Pure: no React, no layout library.
 *
 * A map's prerequisites often repeat what other links already say: if B needs A and C needs
 * B, a link from A to C adds nothing to the picture but another line. Drawing only the direct
 * ones (the transitive reduction) turns the spiderweb back into paths. What a concept needs
 * doesn't change; only what's drawn does.
 */
export function directPrerequisites(concepts: Concept[]): Map<string, string[]> {
  const known = new Set(concepts.map((c) => c.key));
  const needs = new Map(
    concepts.map((c) => [c.key, c.prerequisites.filter((p) => known.has(p))] as const),
  );
  const below = new Map<string, Set<string>>(); // everything a concept builds on, memoized

  function ancestors(key: string, path = new Set<string>()): Set<string> {
    const done = below.get(key);
    if (done) return done;
    const all = new Set<string>();
    if (path.has(key)) return all; // a cycle: maps shouldn't have one, but never loop
    path.add(key);
    for (const p of needs.get(key) ?? []) {
      all.add(p);
      for (const a of ancestors(p, path)) all.add(a);
    }
    path.delete(key);
    below.set(key, all);
    return all;
  }

  const direct = new Map<string, string[]>();
  for (const [key, prerequisites] of needs) {
    // A prerequisite another prerequisite already builds on is implied: leave it out.
    const implied = new Set(prerequisites.flatMap((p) => [...ancestors(p)]));
    direct.set(
      key,
      prerequisites.filter((p) => !implied.has(p)),
    );
  }
  return direct;
}

/** Concepts by branch (area), in the map's own teaching order, areas in order of first use. */
export function byArea(concepts: Concept[]): [string, Concept[]][] {
  const areas = new Map<string, Concept[]>();
  for (const concept of concepts) {
    const list = areas.get(concept.area) ?? [];
    list.push(concept);
    areas.set(concept.area, list);
  }
  return [...areas];
}
