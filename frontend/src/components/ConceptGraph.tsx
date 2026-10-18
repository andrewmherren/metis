import { forceCollide } from "d3-force";
import { useEffect, useMemo, useRef, useState } from "react";
import ForceGraph2D, { type ForceGraphMethods, type NodeObject } from "react-force-graph-2d";

import type { Concept } from "../api";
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

// How essential a concept is to the subject (dev note #201); like required vs elective courses.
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
  nextKey?: string | null; // where "Next lesson" leads: a dashed ring (dev note #203)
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
      const node: NodeObject<GraphNode> = { id: concept.key, concept };
      nodeCache.set(concept.key, node);
      return node;
    });
    const links: GraphLink[] = concepts.flatMap((c) =>
      c.prerequisites.filter((p) => keys.has(p)).map((p) => ({ source: p, target: c.key })),
    );
    return { nodes, links };
  }, [concepts, nodeCache]);

  // Spread nodes out: push them apart and stop labels from overlapping within a row.
  useEffect(() => {
    const graph = graphRef.current;
    if (!graph) return;
    graph.d3Force("charge")?.strength(-220);
    graph.d3Force("link")?.distance(60);
    graph.d3Force("collide", forceCollide(48));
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
      const timer = setTimeout(() => graph.zoomToFit(400, 70 /* room for labels */), 600);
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
  }, [concepts, concepts.length, width, graphHeight, highlighted, highlightKey]);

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
        // Keep redrawing: colors come from CSS variables at draw time, so a theme switch
        // (dev note #205) shows at once, and the current idea's pulse animates (#212).
        autoPauseRedraw={false}
        d3VelocityDecay={0.3}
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

          const fontSize = Math.max(11 / scale, 3);
          ctx.font = `${fontSize}px system-ui, sans-serif`;
          ctx.textAlign = "center";
          ctx.textBaseline = "top";
          ctx.fillStyle = cssVar("--text");
          ctx.fillText(truncate(node.concept.title, 28), x, y + radius + 2);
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

// The idea being learned now pulses so it's easy to spot (dev note #212): a ring that grows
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

function truncate(text: string, length: number): string {
  return text.length > length ? `${text.slice(0, length - 1)}…` : text;
}

function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (ch) => `&#${ch.charCodeAt(0)};`);
}
