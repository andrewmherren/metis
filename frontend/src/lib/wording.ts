// Learner-facing phrasing that the UI composes itself (the API phrases its own codes).

import type { Lesson, UpNext } from "../api";

export function lessons(count: number): string {
  return `${count} ${count === 1 ? "lesson" : "lessons"}`;
}

/** "Emergency fund", for "Up next" under the map and the Next button's tooltip (TECH_SPEC D25). */
export function upNextText(next: UpNext, titles: Map<string, string>): string {
  if (next.kind === "done") return "nothing left for now; you've covered the map";
  if (next.kind === "rest") return "nothing more today: your reviews are done";
  if (next.kind === "choice") {
    const names = next.options.map((key) => titles.get(key) ?? key);
    return `you choose a direction (${names.join(" or ")})`;
  }
  const title = titles.get(next.concept_key ?? "") ?? "";
  const kinds: Partial<Record<Lesson["reason"], string>> = {
    review: " (a quick review)",
    verify: " (a quick check on something you skipped)",
    probe: " (a quick question first)",
    retrieval: " (a quick review, a little early)",
  };
  return `${title}${kinds[next.reason ?? "new"] ?? ""}`;
}

/** A map's name for headings and lists: its short title, trimmed if it's still the whole
 * topic (a map that's being drawn, or one from before titles, TECH_SPEC D37). */
export function mapName(map: { title: string }, max = 80): string {
  return map.title.length > max ? `${map.title.slice(0, max - 1).trimEnd()}…` : map.title;
}

/** "just now", "5 minutes ago", "yesterday", "3 weeks ago": how long since a moment. */
export function ago(when: string | Date, now: Date = new Date()): string {
  const seconds = Math.max(0, (now.getTime() - new Date(when).getTime()) / 1000);
  const minutes = Math.floor(seconds / 60);
  const hours = Math.floor(minutes / 60);
  const days = Math.floor(hours / 24);
  if (minutes < 1) return "just now";
  if (hours < 1) return minutes === 1 ? "a minute ago" : `${minutes} minutes ago`;
  if (days < 1) return hours === 1 ? "an hour ago" : `${hours} hours ago`;
  if (days === 1) return "yesterday";
  if (days < 14) return `${days} days ago`;
  if (days < 60) return `${Math.floor(days / 7)} weeks ago`;
  return `${Math.floor(days / 30)} months ago`;
}

/** "October 20, 2026" for a date like "2026-10-20" (a document's version, TECH_SPEC D67),
 * read as that day where the learner is, not as midnight UTC. */
export function longDate(isoDate: string): string {
  const [year, month, day] = isoDate.split("-").map(Number);
  if (!year || !month || !day) return isoDate;
  return new Date(year, month - 1, day).toLocaleDateString(undefined, {
    year: "numeric",
    month: "long",
    day: "numeric",
  });
}

/** Why a lesson or quick check is on screen, as its eyebrow says it. */
export const REASON_LABELS: Record<Lesson["reason"], string> = {
  new: "New idea",
  continue: "Continuing",
  review: "Quick review",
  verify: "Quick check on something you skipped",
  probe: "A quick question first",
  retrieval: "Quick review",
};

/** "a", "a and b", "a, b and c". */
export function andList(items: string[]): string {
  if (items.length <= 1) return items.join("");
  return `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
}

/** "later today", "tomorrow", "on Friday", "on Nov 3": when something comes, said plainly. */
export function whenNext(when: string | Date, now: Date = new Date()): string {
  const at = new Date(when);
  const dayOf = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const days = Math.round((dayOf(at) - dayOf(now)) / 86_400_000);
  if (days <= 0) return "later today";
  if (days === 1) return "tomorrow";
  if (days < 7) return `on ${at.toLocaleDateString(undefined, { weekday: "long" })}`;
  return `on ${at.toLocaleDateString(undefined, { month: "short", day: "numeric" })}`;
}
