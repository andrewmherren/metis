import { useEffect, useMemo, useRef } from "react";

import { STATUS_LABELS, statusColor } from "../statusStyle";
import Legend from "./Legend";
import { byArea, directPrerequisites } from "./structure";
import type { MapViewProps } from "./types";

// What counts as learned in a branch's count, as on My courses.
const LEARNED = new Set(["passed", "skipped"]);

/**
 * The map as an outline (TECH_SPEC D58): each branch a card, its ideas in teaching order,
 * each with its status and what it builds on. No zooming or panning, readable on a phone, and
 * the order is the structure.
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

  // The idea being learned (or pointed out) scrolls into view: within the outline only.
  // scrollIntoView would scroll every scrolling ancestor too, such as the phone's drawer.
  const focusKey = highlightKey ?? currentKey;
  useEffect(() => {
    const box = scrollRef.current;
    if (!focusKey || !box) return;
    const row = box.querySelector<HTMLElement>(`[data-key="${CSS.escape(focusKey)}"]`);
    if (!row) return;
    const offset = row.getBoundingClientRect().top - box.getBoundingClientRect().top;
    const top = box.scrollTop + offset - (box.clientHeight - row.offsetHeight) / 2;
    box.scrollTo({ top, behavior: "smooth" });
  }, [focusKey]);

  return (
    <div className={`graph ${height === undefined ? "fill" : ""}`}>
      <div
        className="graph-canvas outline-map"
        ref={scrollRef}
        style={height ? { height } : undefined}
      >
        {byArea(concepts).map(([area, list]) => {
          const learned = list.filter((c) => LEARNED.has(c.status)).length;
          return (
            <section
              key={area}
              className={`outline-branch ${highlightArea && highlightArea !== area ? "dim" : ""}`}
            >
              <header>
                <h3>{area}</h3>
                <span className="muted small">
                  {learned} of {list.length} learned
                </span>
              </header>
              <ol>
                {list.map((concept) => {
                  const before = (needs.get(concept.key) ?? []).map((k) => titles.get(k) ?? k);
                  const here = concept.key === currentKey;
                  const next = !here && concept.key === nextKey;
                  return (
                    <li key={concept.key} data-key={concept.key}>
                      <button
                        type="button"
                        className={`outline-idea ${here ? "current" : ""}`}
                        style={{ borderLeftColor: statusColor(concept.status) }}
                        onClick={() => onSelect?.(concept)}
                      >
                        <span className="outline-text">
                          <span className="outline-title">
                            {concept.title}
                            {here && <span className="outline-tag">Now</span>}
                            {next && <span className="outline-tag next">Up next</span>}
                          </span>
                          {before.length > 0 && (
                            <span className="outline-needs">Builds on {before.join(", ")}</span>
                          )}
                        </span>
                        <span className={`outline-status status-${concept.status}`}>
                          {STATUS_LABELS[concept.status]}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ol>
            </section>
          );
        })}
      </div>
      <Legend />
    </div>
  );
}
