// Words and numbers for the engagement charts (TECH_SPEC D70; components/admin/EngagementPanel).

export interface Change {
  text: string; // "+12%", "−5%", "no change"
  direction: "up" | "down" | "flat";
}

/** How a figure moved since the period before; null when there was nothing before. */
export function change(now: number, before: number): Change | null {
  if (before === 0) return null;
  const ratio = (now - before) / before;
  const rounded = Math.round(ratio * 100);
  if (rounded === 0) return { text: "no change", direction: "flat" };
  return {
    text: `${rounded > 0 ? "+" : "−"}${Math.abs(rounded)}%`,
    direction: rounded > 0 ? "up" : "down",
  };
}

export function percent(value: number | null | undefined): string {
  return value === null || value === undefined ? "–" : `${Math.round(value * 100)}%`;
}

/** "45 min", "1 h 5 min". */
export function minutes(value: number | null | undefined): string {
  if (value === null || value === undefined) return "–";
  const whole = Math.round(value);
  if (whole < 60) return `${whole} min`;
  const rest = whole % 60;
  return rest ? `${Math.floor(whole / 60)} h ${rest} min` : `${whole / 60} h`;
}

/** "Mar 3" for "2026-03-03", read as that day wherever the admin is. */
export function shortDay(isoDate: string): string {
  const [year, month, day] = isoDate.split("-").map(Number);
  return new Date(year, month - 1, day).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
  });
}

/** What the quick ratio says, in words. */
export function growthWord(quickRatio: number | null | undefined): string {
  if (quickRatio === null || quickRatio === undefined) return "nobody lost";
  if (quickRatio > 1.05) return "growing";
  if (quickRatio < 0.95) return "shrinking";
  return "holding steady";
}
