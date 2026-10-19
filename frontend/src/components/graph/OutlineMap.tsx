import { useEffect, useMemo, useRef } from "react";

import { STATUS_LABELS, statusColor } from "../statusStyle";
import Legend from "./Legend";
import { byArea, directPrerequisites } from "./structure";
import type { MapViewProps } from "./types";

/**
 * The map as an outline (TECH_SPEC D58): each branch a section, its ideas in teaching order,
 * each with what it builds on. No zooming or panning, readable on a phone, and the order is
 * the structure.
 */
export default function OutlineMap({
  concepts,
  currentKey,
  nextKey,
  highlightKey,
  onSelect,
  height,
}: MapViewProps) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const titles = useMemo(() => new Map(concepts.map((c) => [c.key, c.title])), [concepts]);
  const needs = useMemo(() => directPrerequisites(concepts), [concepts]);
  const highlightArea = concepts.find((c) => c.key === highlightKey)?.area;

  // The idea being learned (or pointed out) scrolls into view.
  const focusKey = highlightKey ?? currentKey;
  useEffect(() => {
    if (!focusKey) return;
    const row = scrollRef.current?.querySelector(`[data-key="${CSS.escape(focusKey)}"]`);
    row?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [focusKey]);

  return (
    <div className={`graph ${height === undefined ? "fill" : ""}`}>
      <div
        className="graph-canvas outline-map"
        ref={scrollRef}
        style={height ? { height } : undefined}
      >
        {byArea(concepts).map(([area, list]) => (
          <section key={area} className={highlightArea && highlightArea !== area ? "dim" : ""}>
            <h3>{area}</h3>
            <ol>
              {list.map((concept) => {
                const before = (needs.get(concept.key) ?? []).map((k) => titles.get(k) ?? k);
                return (
                  <li key={concept.key} data-key={concept.key}>
                    <button
                      type="button"
                      className={[
                        "outline-idea",
                        concept.key === currentKey ? "current" : "",
                        concept.key === nextKey ? "next" : "",
                      ].join(" ")}
                      onClick={() => onSelect?.(concept)}
                    >
                      <span
                        className="swatch"
                        style={{ background: statusColor(concept.status) }}
                        aria-hidden
                      />
                      <span className="outline-title">{concept.title}</span>
                      <span className="muted small">{STATUS_LABELS[concept.status]}</span>
                    </button>
                    {before.length > 0 && (
                      <p className="muted small outline-needs">After: {before.join(", ")}</p>
                    )}
                  </li>
                );
              })}
            </ol>
          </section>
        ))}
      </div>
      <Legend />
    </div>
  );
}
