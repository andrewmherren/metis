// Learner-facing phrasing that the UI composes itself (the API phrases its own codes).

import type { Lesson, UpNext } from "../api";

export function lessons(count: number): string {
  return `${count} ${count === 1 ? "lesson" : "lessons"}`;
}

/** "Emergency fund", for "Up next" under the map and the Next button's tooltip (TECH_SPEC D25). */
export function upNextText(next: UpNext, titles: Map<string, string>): string {
  if (next.kind === "done") return "nothing left for now; you've covered the map";
  if (next.kind === "choice") {
    const names = next.options.map((key) => titles.get(key) ?? key);
    return `you choose a direction (${names.join(" or ")})`;
  }
  const title = titles.get(next.concept_key ?? "") ?? "";
  const kinds: Partial<Record<Lesson["reason"], string>> = {
    review: " (a quick review)",
    verify: " (a quick check on something you skipped)",
    probe: " (a quick question first)",
    retrieval: " (a quick refresher)",
  };
  return `${title}${kinds[next.reason ?? "new"] ?? ""}`;
}

/** A map's name for headings and lists: its short title, trimmed if it's still the whole
 * topic (a map that's being drawn, or one from before titles, TECH_SPEC D37). */
export function mapName(map: { title: string }, max = 80): string {
  return map.title.length > max ? `${map.title.slice(0, max - 1).trimEnd()}…` : map.title;
}
