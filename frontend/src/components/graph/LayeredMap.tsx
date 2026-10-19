import dagre from "@dagrejs/dagre";
import { useEffect, useMemo, useRef, useState } from "react";

import type { Concept } from "../../api";
import { STATUS_LABELS, statusColor } from "../statusStyle";
import Legend from "./Legend";
import { directPrerequisites } from "./structure";
import type { MapViewProps } from "./types";

const NODE_WIDTH = 168;
const NODE_HEIGHT = 44;
const LINE_CHARS = 24; // a label wraps onto two lines at about this many characters
const ZOOMS = [0.5, 0.65, 0.8, 1, 1.25];

interface Placed {
  concept: Concept;
  x: number; // the node's center
  y: number;
  lines: string[];
}

/**
 * The map in levels (TECH_SPEC D58): foundations at the top, each idea one level below the
 * last thing it builds on, laid out by dagre to keep lines from crossing. Labels are drawn at
 * reading size and the panel scrolls, so a large slice of the map is readable at once; the
 * zoom buttons trade reading size for overview. Only direct prerequisites are drawn.
 */
export default function LayeredMap({
  concepts,
  currentKey,
  nextKey,
  highlightKey,
  onSelect,
  height,
}: MapViewProps) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const [zoom, setZoom] = useState(1);

  const layout = useMemo(() => {
    const graph = new dagre.graphlib.Graph();
    graph.setGraph({ rankdir: "TB", nodesep: 20, ranksep: 44, marginx: 16, marginy: 16 });
    graph.setDefaultEdgeLabel(() => ({}));
    for (const concept of concepts) {
      graph.setNode(concept.key, { width: NODE_WIDTH, height: NODE_HEIGHT });
    }
    for (const [key, needs] of directPrerequisites(concepts)) {
      for (const need of needs) graph.setEdge(need, key);
    }
    dagre.layout(graph);
    const placed: Placed[] = concepts.map((concept) => {
      const node = graph.node(concept.key);
      return { concept, x: node.x, y: node.y, lines: wrap(concept.title) };
    });
    const edges = graph.edges().map((e) => ({
      id: `${e.v}>${e.w}`,
      from: e.v,
      to: e.w,
      points: graph.edge(e).points ?? [],
    }));
    const size = graph.graph();
    return { placed, edges, width: size.width ?? 0, height: size.height ?? 0 };
  }, [concepts]);

  // The idea being learned (or pointed out) scrolls into the middle of the panel.
  const focusKey = highlightKey ?? currentKey;
  useEffect(() => {
    const panel = scrollRef.current;
    const target = layout.placed.find((p) => p.concept.key === focusKey);
    if (!panel || !target) return;
    panel.scrollTo({
      left: target.x * zoom - panel.clientWidth / 2,
      top: target.y * zoom - panel.clientHeight / 2,
      behavior: "smooth",
    });
  }, [focusKey, layout, zoom]);

  // A hovered branch option: its branch stays bright, the rest dims.
  const branch = useMemo(() => {
    const target = concepts.find((c) => c.key === highlightKey);
    if (!target) return null;
    return new Set(concepts.filter((c) => c.area === target.area).map((c) => c.key));
  }, [concepts, highlightKey]);
  const dim = (key: string) => branch !== null && !branch.has(key);

  function step(by: number) {
    const at = ZOOMS.indexOf(zoom);
    setZoom(ZOOMS[Math.min(ZOOMS.length - 1, Math.max(0, at + by))]);
  }

  return (
    <div className={`graph ${height === undefined ? "fill" : ""}`}>
      <div
        className="graph-canvas layered-map"
        ref={scrollRef}
        style={height ? { height } : undefined}
      >
        <svg
          width={layout.width * zoom}
          height={layout.height * zoom}
          viewBox={`0 0 ${layout.width} ${layout.height}`}
          role="group"
          aria-label="The course map, in levels"
        >
          {layout.edges.map((edge) => (
            <path
              key={edge.id}
              className={`layered-edge ${dim(edge.from) || dim(edge.to) ? "dim" : ""}`}
              d={path(edge.points)}
            />
          ))}
          {layout.placed.map(({ concept, x, y, lines }) => (
            <g
              key={concept.key}
              className={[
                "layered-node",
                concept.key === currentKey ? "current" : "",
                concept.key === nextKey ? "next" : "",
                dim(concept.key) ? "dim" : "",
              ].join(" ")}
              transform={`translate(${x - NODE_WIDTH / 2}, ${y - NODE_HEIGHT / 2})`}
              role="button"
              tabIndex={0}
              aria-label={`${concept.title}: ${STATUS_LABELS[concept.status]}`}
              onClick={() => onSelect?.(concept)}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") onSelect?.(concept);
              }}
            >
              <title>{`${concept.title}: ${STATUS_LABELS[concept.status]}`}</title>
              <rect
                className="layered-box"
                width={NODE_WIDTH}
                height={NODE_HEIGHT}
                rx={8}
                style={{ stroke: statusColor(concept.status) }}
              />
              <rect
                width={6}
                height={NODE_HEIGHT}
                rx={3}
                style={{ fill: statusColor(concept.status) }}
              />
              {lines.map((line, i) => (
                <text key={i} x={14} y={NODE_HEIGHT / 2 + (i - (lines.length - 1) / 2) * 14 + 4}>
                  {line}
                </text>
              ))}
            </g>
          ))}
        </svg>
      </div>
      <Legend>
        <li className="layered-zoom">
          <button
            type="button"
            className="link"
            disabled={zoom === ZOOMS[0]}
            onClick={() => step(-1)}
            aria-label="Zoom out"
          >
            −
          </button>
          {Math.round(zoom * 100)}%
          <button
            type="button"
            className="link"
            disabled={zoom === ZOOMS[ZOOMS.length - 1]}
            onClick={() => step(1)}
            aria-label="Zoom in"
          >
            +
          </button>
        </li>
      </Legend>
    </div>
  );
}

/** A title on at most two lines; a longer one is cut short (the tooltip has it whole). */
export function wrap(title: string, chars = LINE_CHARS): string[] {
  const lines: string[] = [];
  let line = "";
  for (const word of title.split(/\s+/)) {
    if (line && `${line} ${word}`.length > chars) {
      lines.push(line);
      line = word;
    } else {
      line = line ? `${line} ${word}` : word;
    }
  }
  if (line) lines.push(line);
  if (lines.length <= 2) return lines;
  const second = lines.slice(1).join(" ");
  return [lines[0], `${second.slice(0, chars - 1)}…`];
}

function path(points: { x: number; y: number }[]): string {
  if (!points.length) return "";
  const [first, ...rest] = points;
  return `M${first.x},${first.y} ${rest.map((p) => `L${p.x},${p.y}`).join(" ")}`;
}
