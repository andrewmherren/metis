import type { ConceptStatus } from "../api";

// Learner-facing wording is always positive (TECH_SPEC D17): "unproven" is "Keep practicing".
export const STATUS_LABELS: Record<ConceptStatus, string> = {
  passed: "Learned",
  skipped: "Skipped ahead",
  unproven: "Keep practicing",
  learning: "Learning",
  available: "Ready",
  locked: "Coming later",
};

// Graph node colors; read from CSS variables so light/dark themes both work.
const STATUS_VARS: Record<ConceptStatus, string> = {
  passed: "--node-passed",
  skipped: "--node-skipped",
  unproven: "--node-unproven",
  learning: "--node-learning",
  available: "--node-available",
  locked: "--node-locked",
};

export function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || "#888";
}

export function statusColor(status: ConceptStatus): string {
  return cssVar(STATUS_VARS[status]);
}

export const LEGEND: ConceptStatus[] = [
  "passed",
  "skipped",
  "unproven",
  "learning",
  "available",
  "locked",
];
