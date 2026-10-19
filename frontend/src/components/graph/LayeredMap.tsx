import dagre from "@dagrejs/dagre";
import { type PointerEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";

import type { Concept } from "../../api";
import { STATUS_LABELS, statusColor } from "../statusStyle";
import Legend from "./Legend";
import { directPrerequisites } from "./structure";
import type { MapViewProps } from "./types";

const NODE_WIDTH = 168;
const NODE_HEIGHT = 44;
const LINE_CHARS = 24; // a label wraps onto two lines at about this many characters
const MIN_SCALE = 0.2;
const MAX_SCALE = 2.5;
const DRAG_SLOP = 4; // pixels a press moves before it's a drag, not a click

interface Placed {
  concept: Concept;
  x: number; // the node's center
  y: number;
  lines: string[];
}

interface View {
  scale: number;
  x: number; // where the map's origin sits in the panel, in pixels
  y: number;
}

/**
 * The map in levels (TECH_SPEC D58): foundations at the top, each idea one level below the
 * last thing it builds on, laid out by dagre to keep lines from crossing. Steered like the
 * web view: the wheel or a pinch zooms around the pointer, dragging pans, and the buttons
 * zoom or fit the whole map. It opens at reading size on the current idea. Only direct
 * prerequisites are drawn.
 */
export default function LayeredMap({
  concepts,
  currentKey,
  nextKey,
  highlightKey,
  onSelect,
  height,
}: MapViewProps) {
  const panelRef = useRef<HTMLDivElement>(null);
  const [view, setView] = useState<View>({ scale: 1, x: 0, y: 0 });
  const moved = useRef(false); // the learner has zoomed or panned since the last focus
  const lastFocus = useRef<string | null | undefined>(undefined);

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

  /** Zoom by `factor` keeping the map point under (px, py) in the panel where it is. */
  const zoomAt = useCallback((factor: number, px: number, py: number) => {
    moved.current = true;
    setView((v) => {
      const scale = Math.min(MAX_SCALE, Math.max(MIN_SCALE, v.scale * factor));
      const k = scale / v.scale;
      return { scale, x: px - (px - v.x) * k, y: py - (py - v.y) * k };
    });
  }, []);

  const center = useCallback((x: number, y: number, scale: number) => {
    const panel = panelRef.current;
    if (!panel) return;
    setView({ scale, x: panel.clientWidth / 2 - x * scale, y: panel.clientHeight / 2 - y * scale });
  }, []);

  function fit() {
    const panel = panelRef.current;
    if (!panel || !layout.width) return;
    const scale = Math.max(
      MIN_SCALE,
      Math.min(1, panel.clientWidth / layout.width, panel.clientHeight / layout.height),
    );
    center(layout.width / 2, layout.height / 2, scale);
    moved.current = true;
  }

  function zoomBy(factor: number) {
    const panel = panelRef.current;
    if (panel) zoomAt(factor, panel.clientWidth / 2, panel.clientHeight / 2);
  }

  // The idea being learned (or pointed out) comes to the middle, at reading size. While a
  // map is still being drawn it grows with each idea; once the learner has zoomed or panned,
  // only a new idea to point at moves the view, so it doesn't snap back under them.
  const focusKey = highlightKey ?? currentKey;
  useEffect(() => {
    const newFocus = focusKey !== lastFocus.current;
    lastFocus.current = focusKey;
    if (moved.current && !newFocus) return;
    if (newFocus) moved.current = false;
    const target = layout.placed.find((p) => p.concept.key === focusKey);
    if (target) center(target.x, target.y, 1);
    else center(layout.width / 2, NODE_HEIGHT * 2, 1);
  }, [focusKey, layout, center]);

  // The wheel zooms around the pointer. Not a React handler: it must cancel the page scroll.
  useEffect(() => {
    const panel = panelRef.current;
    if (!panel) return;
    function wheel(event: WheelEvent) {
      event.preventDefault();
      const box = panel!.getBoundingClientRect();
      zoomAt(Math.exp(-event.deltaY * 0.0015), event.clientX - box.left, event.clientY - box.top);
    }
    panel.addEventListener("wheel", wheel, { passive: false });
    return () => panel.removeEventListener("wheel", wheel);
  }, [zoomAt]);

  // Dragging pans; two fingers pinch to zoom. A press that barely moves is a click.
  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const dragged = useRef(false);
  const pinch = useRef<number | null>(null);

  function down(event: PointerEvent<HTMLDivElement>) {
    pointers.current.set(event.pointerId, { x: event.clientX, y: event.clientY });
    dragged.current = false;
    pinch.current = null;
  }

  function move(event: PointerEvent<HTMLDivElement>) {
    const last = pointers.current.get(event.pointerId);
    if (!last) return;
    const now = { x: event.clientX, y: event.clientY };
    if (pointers.current.size === 2) {
      pointers.current.set(event.pointerId, now);
      const [a, b] = [...pointers.current.values()];
      const distance = Math.hypot(a.x - b.x, a.y - b.y);
      if (pinch.current) {
        const box = panelRef.current!.getBoundingClientRect();
        zoomAt(distance / pinch.current, (a.x + b.x) / 2 - box.left, (a.y + b.y) / 2 - box.top);
      }
      pinch.current = distance;
      dragged.current = true;
      return;
    }
    const dx = now.x - last.x;
    const dy = now.y - last.y;
    if (!dragged.current && Math.hypot(dx, dy) < DRAG_SLOP) return;
    if (!dragged.current) event.currentTarget.setPointerCapture(event.pointerId);
    dragged.current = true;
    moved.current = true;
    pointers.current.set(event.pointerId, now);
    setView((v) => ({ ...v, x: v.x + dx, y: v.y + dy }));
  }

  function up(event: PointerEvent<HTMLDivElement>) {
    pointers.current.delete(event.pointerId);
    pinch.current = null;
  }

  function select(concept: Concept) {
    if (!dragged.current) onSelect?.(concept);
  }

  // A hovered branch option: its branch stays bright, the rest dims.
  const branch = useMemo(() => {
    const target = concepts.find((c) => c.key === highlightKey);
    if (!target) return null;
    return new Set(concepts.filter((c) => c.area === target.area).map((c) => c.key));
  }, [concepts, highlightKey]);
  const dim = (key: string) => branch !== null && !branch.has(key);

  return (
    <div className={`graph ${height === undefined ? "fill" : ""}`}>
      <div
        className="graph-canvas layered-map"
        ref={panelRef}
        style={height ? { height } : undefined}
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={up}
        onPointerCancel={up}
      >
        <svg width="100%" height="100%" role="group" aria-label="The course map, in levels">
          <g transform={`translate(${view.x}, ${view.y}) scale(${view.scale})`}>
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
                onClick={() => select(concept)}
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
          </g>
        </svg>
      </div>
      <Legend>
        <li className="layered-zoom">
          <button type="button" className="link" onClick={() => zoomBy(1 / 1.25)} aria-label="Zoom out">
            −
          </button>
          {Math.round(view.scale * 100)}%
          <button type="button" className="link" onClick={() => zoomBy(1.25)} aria-label="Zoom in">
            +
          </button>
          <button type="button" className="link small" onClick={fit}>
            Fit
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
