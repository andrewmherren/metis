import { forceCollide } from "d3-force";
import { useEffect, useMemo, useRef, useState } from "react";
import ForceGraph2D, { type ForceGraphMethods, type NodeObject } from "react-force-graph-2d";

import type { Concept } from "../api";
import { directPrerequisites } from "./graph/structure";
import { cssVar, LEGEND, STATUS_LABELS, statusColor } from "./statusStyle";
import "../styles/graph.css";

interface GraphNode {
  id: string;
  concept: Concept;
}

interface GraphLink {
  source: string;
  target: string;
}

const MAX_HIGHLIGHT_ZOOM = 2.5;
const FOCUS_ZOOM = 1.6; // "Follow my place": close enough to read the labels
const LABEL_CHARS = 26;
const READABLE_SCALE = 0.6; // below this, only key labels are drawn (the rest are a blur)

/** How the map frames itself (learner feedback): everything, or the learner's place in it. */
export type MapView = "fit" | "focus";

// How essential a concept is to the subject (TECH_SPEC D24); like required vs elective courses.
const IMPORTANCE_LABELS: Record<number, string> = {
  5: "Essential",
  4: "Important",
  3: "Useful",
  2: "Nice to know",
  1: "Elective",
};

interface Props {
  concepts: Concept[];
  currentKey?: string | null;
  onSelect?: (concept: Concept) => void;
  height?: number; // fixed height; omit to fill the parent's height
  // A concept to point out (e.g. a branch option being hovered): it's ringed, the rest of
  // its branch stays bright, everything else dims, and the view zooms to the branch.
  highlightKey?: string | null;
  nextKey?: string | null; // where "Next lesson" leads: a dashed ring (TECH_SPEC D25)
  view?: MapView;
}

/**
 * The curriculum as a living, force-directed graph shaped like an inverted tree: foundations
 * at the bottom, branches growing upward. New concepts glide in as they arrive, and existing
 * nodes keep their positions because node objects are reused across updates.
 */
export default function ConceptGraph({
  concepts,
  currentKey,
  onSelect,
  height,
  highlightKey,
  nextKey,
  view = "fit",
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLDivElement>(null);
  const graphRef = useRef<ForceGraphMethods<NodeObject<GraphNode>> | undefined>(undefined);
  // Node objects are reused across updates so nodes keep their positions as the map grows.
  const [nodeCache] = useState(() => new Map<string, NodeObject<GraphNode>>());
  const [width, setWidth] = useState(600);
  const [fillHeight, setFillHeight] = useState(400);

  useEffect(() => {
    const element = canvasRef.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => {
      setWidth(entry.contentRect.width);
      setFillHeight(entry.contentRect.height);
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  const graphHeight = height ?? Math.max(fillHeight, 160);

  const data = useMemo(() => {
    const keys = new Set(concepts.map((c) => c.key));
    const nodes = concepts.map((concept) => {
      const existing = nodeCache.get(concept.key);
      if (existing) {
        existing.concept = concept;
        return existing;
      }
      // Start a new concept beside what it builds on, so it glides in instead of flying
      // across the map and setting everything bouncing (learner feedback).
      const parent = concept.prerequisites.map((p) => nodeCache.get(p)).find((p) => p?.x);
      const node: NodeObject<GraphNode> = parent
        ? {
            id: concept.key,
            concept,
            x: (parent.x ?? 0) + spread(concept.key),
            y: (parent.y ?? 0) - 60,
          }
        : { id: concept.key, concept };
      nodeCache.set(concept.key, node);
      return node;
    });
    // Only direct prerequisites: links another path implies only add to the web (D58).
    const direct = directPrerequisites(concepts);
    const links: GraphLink[] = concepts.flatMap((c) =>
      (direct.get(c.key) ?? []).filter((p) => keys.has(p)).map((p) => ({ source: p, target: c.key })),
    );
    return { nodes, links };
  }, [concepts, nodeCache]);

  // Spread nodes out: push them apart and stop labels from overlapping within a row.
  useEffect(() => {
    const graph = graphRef.current;
    if (!graph) return;
    graph.d3Force("charge")?.strength(-200);
    graph.d3Force("link")?.distance(60);
    // Room for each label, not just its dot, so neighbors' titles don't overlap.
    graph.d3Force(
      "collide",
      forceCollide<NodeObject<GraphNode>>((node) => labelWidth(node.concept.title) / 2 + 6),
    );
    graph.d3ReheatSimulation();
  }, []);

  // The highlighted concept's branch: concepts in its area, plus the concept itself.
  const highlighted = useMemo(() => {
    const target = concepts.find((c) => c.key === highlightKey);
    if (!target) return null;
    return new Set(concepts.filter((c) => c.area === target.area).map((c) => c.key));
  }, [concepts, highlightKey]);

  // Keep the whole map in view as it grows, or frame the highlighted branch together with
  // where the learner is coming from (its prerequisites), without zooming in too far.
  useEffect(() => {
    const graph = graphRef.current;
    if (!graph) return;
    if (!highlighted || !highlightKey) {
      const timer = setTimeout(() => {
        const current = currentKey ? nodeCache.get(currentKey) : undefined;
        if (view === "focus" && current?.x !== undefined && current.y !== undefined) {
          // Zoom first, at once: animating zoom and pan together cut the pan short, leaving
          // the idea off-center (learner feedback). Then center it across, and up and down as
          // far as the map allows, so an idea at the bottom sits near the bottom edge
          // instead of leaving half the panel empty.
          graph.zoom(FOCUS_ZOOM, 0);
          const box = graph.getGraphBbox();
          const halfHeight = graphHeight / 2 / FOCUS_ZOOM;
          const labelRoom = 30 / FOCUS_ZOOM;
          const y = box
            ? clampCenter(current.y, box.y[0] - labelRoom, box.y[1] + labelRoom, halfHeight)
            : current.y;
          graph.centerAt(current.x, y, 500);
        } else {
          graph.zoomToFit(400, 70 /* room for labels */);
        }
      }, 600);
      return () => clearTimeout(timer);
    }
    const target = concepts.find((c) => c.key === highlightKey);
    const frame = new Set([...highlighted, ...(target?.prerequisites ?? [])]);
    const box = graph.getGraphBbox((node) => frame.has(String(node.id)));
    if (!box) return;
    const padding = 90;
    const zoom = Math.min(
      MAX_HIGHLIGHT_ZOOM,
      width / (box.x[1] - box.x[0] + 2 * padding),
      graphHeight / (box.y[1] - box.y[0] + 2 * padding),
    );
    graph.centerAt((box.x[0] + box.x[1]) / 2, (box.y[0] + box.y[1]) / 2, 400);
    graph.zoom(zoom, 400);
  }, [
    concepts,
    concepts.length,
    width,
    graphHeight,
    highlighted,
    highlightKey,
    view,
    currentKey,
    nodeCache,
  ]);

  return (
    <div className={`graph ${height === undefined ? "fill" : ""}`} ref={containerRef}>
      <div className="graph-canvas" ref={canvasRef} style={height ? { height } : undefined}>
      <ForceGraph2D<GraphNode, GraphLink>
        ref={graphRef}
        graphData={data}
        width={width}
        height={graphHeight}
        dagMode="bu"
        dagLevelDistance={70}
        onDagError={() => undefined}
        cooldownTicks={150}
        // Settle quickly and damp the motion: the map grows while concepts stream in, and
        // each arrival reheats the layout (learner feedback).
        d3AlphaDecay={0.05}
        // Keep redrawing: colors come from CSS variables at draw time, so a theme switch
        // shows at once, and the current idea's pulse animates (TECH_SPEC D25).
        autoPauseRedraw={false}
        d3VelocityDecay={0.5}
        linkColor={() => cssVar("--edge")}
        linkDirectionalArrowLength={4}
        linkDirectionalArrowRelPos={1}
        nodeLabel={(node) => {
          const c = node.concept;
          return `<strong>${escapeHtml(c.title)}</strong><br/>${escapeHtml(c.area)} · ${
            STATUS_LABELS[c.status]
          }<br/>${escapeHtml(c.summary)}<br/><span class="graph-scores">${
            IMPORTANCE_LABELS[c.importance] ?? ""
          } · Fits your goal: ${c.goal_relevance}/5 · Priority for you: ${Math.round(c.priority)}</span>`;
        }}
        onNodeClick={(node) => onSelect?.(node.concept)}
        nodeCanvasObject={(node, ctx, scale) => {
          // Bigger nodes matter more to this learner (TECH_SPEC D24).
          const radius = 5 + (node.concept.priority / 100) * 6;
          const x = node.x ?? 0;
          const y = node.y ?? 0;
          ctx.globalAlpha = highlighted && !highlighted.has(String(node.id)) ? 0.25 : 1;
          if (node.id === highlightKey) {
            ctx.beginPath();
            ctx.arc(x, y, radius + 6, 0, 2 * Math.PI);
            ctx.strokeStyle = cssVar("--warn");
            ctx.lineWidth = 3;
            ctx.stroke();
          }
          if (node.id === nextKey && node.id !== highlightKey) {
            ctx.beginPath();
            ctx.arc(x, y, radius + 5, 0, 2 * Math.PI);
            ctx.setLineDash([3, 3]);
            ctx.strokeStyle = cssVar("--accent");
            ctx.lineWidth = 2;
            ctx.stroke();
            ctx.setLineDash([]);
          }
          if (node.id === currentKey) {
            ctx.beginPath();
            ctx.arc(x, y, radius + 4, 0, 2 * Math.PI);
            ctx.fillStyle = cssVar("--accent-soft");
            ctx.fill();
            if (!reducedMotion) drawPulse(ctx, x, y, radius, cssVar("--node-learning"));
          }
          ctx.beginPath();
          ctx.arc(x, y, radius, 0, 2 * Math.PI);
          ctx.fillStyle = statusColor(node.concept.status);
          ctx.fill();
          ctx.lineWidth = node.id === currentKey ? 2.5 : 1;
          ctx.strokeStyle = node.id === currentKey ? cssVar("--accent") : cssVar("--edge");
          ctx.stroke();

          // Zoomed far out, labels are an unreadable blur: show only the ones that matter.
          const key = node.id === currentKey || node.id === nextKey || node.id === highlightKey;
          if (scale >= READABLE_SCALE || key) {
            const fontSize = Math.max(11 / scale, 3);
            ctx.font = `${fontSize}px system-ui, sans-serif`;
            ctx.textAlign = "center";
            ctx.fillStyle = cssVar("--text");
            // Neighbors in a row alternate above and below, so long titles don't collide.
            const above = stagger(String(node.id));
            ctx.textBaseline = above ? "bottom" : "top";
            const offset = radius + 2;
            ctx.fillText(
              truncate(node.concept.title, LABEL_CHARS),
              x,
              above ? y - offset : y + offset,
            );
          }
          ctx.globalAlpha = 1;
        }}
        nodePointerAreaPaint={(node, color, ctx) => {
          ctx.beginPath();
          ctx.arc(node.x ?? 0, node.y ?? 0, 10, 0, 2 * Math.PI);
          ctx.fillStyle = color;
          ctx.fill();
        }}
      />
      </div>
      <ul className="legend">
        {LEGEND.map((status) => (
          <li key={status}>
            <span className="swatch" style={{ background: statusColor(status) }} />
            {STATUS_LABELS[status]}
          </li>
        ))}
        <li className="legend-size" title="Priority blends how essential an idea is with how much it serves your goal. Hover an idea for its scores.">
          <span className="size-dots" aria-hidden>
            <span />
            <span />
          </span>
          Bigger = higher priority for you
        </li>
      </ul>
    </div>
  );
}

// The idea being learned now pulses so it's easy to spot (TECH_SPEC D25): a ring that grows
// and fades every PULSE_MS. The graph redraws continuously, so this animates for free.
const PULSE_MS = 1600;
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function drawPulse(ctx: CanvasRenderingContext2D, x: number, y: number, radius: number, color: string) {
  const t = (performance.now() % PULSE_MS) / PULSE_MS;
  ctx.save();
  ctx.globalAlpha *= 1 - t;
  ctx.beginPath();
  ctx.arc(x, y, radius + 3 + t * 10, 0, 2 * Math.PI);
  ctx.strokeStyle = color;
  ctx.lineWidth = 2;
  ctx.stroke();
  ctx.restore();
}

/** Roughly how wide a label is at scale 1 (11px system-ui), for collision spacing. */
function labelWidth(title: string): number {
  return Math.min(title.length, LABEL_CHARS) * 5.6;
}

/** A center for `value` that keeps the view inside [low, high] when the map is taller than
 * the view; when it's shorter, the middle of the map. */
function clampCenter(value: number, low: number, high: number, half: number): number {
  if (high - low <= 2 * half) return (low + high) / 2;
  return Math.min(Math.max(value, low + half), high - half);
}

function hash(id: string): number {
  let value = 0;
  for (const ch of id) value = (value * 31 + ch.charCodeAt(0)) | 0;
  return value;
}

/** A stable half of the nodes put their label above (by id), the rest below. */
function stagger(id: string): boolean {
  return (hash(id) & 1) === 1;
}

/** A small, stable sideways offset (-20..20), so siblings don't start on top of each other. */
function spread(id: string): number {
  return (Math.abs(hash(id)) % 41) - 20;
}

function truncate(text: string, length: number): string {
  return text.length > length ? `${text.slice(0, length - 1)}…` : text;
}

function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (ch) => `&#${ch.charCodeAt(0)};`);
}
