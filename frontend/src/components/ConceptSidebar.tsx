import type { Concept, ConceptStatus } from "../api";

const LABELS: Record<ConceptStatus, string> = {
  mastered: "Mastered",
  review_due: "Review due",
  in_progress: "Learning",
  available: "Ready",
  locked: "Coming later",
};

interface Props {
  concepts: Concept[];
  currentKey: string | null;
}

/** Progress through the map: every concept with its status and mastery. */
export default function ConceptSidebar({ concepts, currentKey }: Props) {
  const mastered = concepts.filter((c) => c.status === "mastered" || c.status === "review_due");
  return (
    <aside className="sidebar card">
      <h2>Your progress</h2>
      <p className="muted small">
        {mastered.length} of {concepts.length} mastered
      </p>
      <ol className="concept-list">
        {concepts.map((c) => (
          <li
            key={c.key}
            className={`concept ${c.status} ${c.key === currentKey ? "current" : ""}`}
            title={c.status === "locked" ? c.why_it_matters : c.summary}
          >
            <span className="concept-title">{c.title}</span>
            <span className="concept-status">{LABELS[c.status]}</span>
            {c.status !== "locked" && (
              <span className="meter" aria-label={`Mastery ${Math.round(c.mastery * 100)}%`}>
                <span style={{ width: `${Math.round(c.mastery * 100)}%` }} />
              </span>
            )}
          </li>
        ))}
      </ol>
    </aside>
  );
}
