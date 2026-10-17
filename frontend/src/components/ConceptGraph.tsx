import { forceCollide } from "d3-force";
import { useEffect, useMemo, useRef, useState } from "react";
import ForceGraph2D, { type ForceGraphMethods, type NodeObject } from "react-force-graph-2d";

import type { Concept } from "../api";
import { cssVar, LEGEND, STATUS_LABELS, statusColor } from "./statusStyle";

interface GraphNode {
  id: string;
  concept: Concept;
}

interface GraphLink {
  source: string;
  target: string;
}

interface Props {
  concepts: Concept[];
  currentKey?: string | null;
  onSelect?: (concept: Concept) => void;
  height?: number; // fixed height; omit to fill the parent's height
}

/**
 * The curriculum as a living, force-directed graph shaped like an inverted tree: foundations
 * at the bottom, branches growing upward. New concepts glide in as they arrive, and existing
 * nodes keep their positions because node objects are reused across updates.
 */
export default function ConceptGraph({ concepts, currentKey, onSelect, height }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLDivElement>(null);
  const graphRef = useRef<ForceGraphMethods<NodeObject<GraphNode>> | undefined>(undefined);
  const nodesRef = useRef(new Map<string, NodeObject<GraphNode>>());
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
      const existing = nodesRef.current.get(concept.key);
      if (existing) {
        existing.concept = concept;
        return existing;
      }
      const node: NodeObject<GraphNode> = { id: concept.key, concept };
      nodesRef.current.set(concept.key, node);
      return node;
    });
    const links: GraphLink[] = concepts.flatMap((c) =>
      c.prerequisites.filter((p) => keys.has(p)).map((p) => ({ source: p, target: c.key })),
    );
    return { nodes, links };
  }, [concepts]);

  // Spread nodes out: push them apart and stop labels from overlapping within a row.
  useEffect(() => {
    const graph = graphRef.current;
    if (!graph) return;
    graph.d3Force("charge")?.strength(-220);
    graph.d3Force("link")?.distance(60);
    graph.d3Force("collide", forceCollide(48));
    graph.d3ReheatSimulation();
  }, []);

  // Keep the whole map in view as it grows.
  useEffect(() => {
    const timer = setTimeout(() => graphRef.current?.zoomToFit(400, 70) /* room for labels */, 600);
    return () => clearTimeout(timer);
  }, [concepts.length, width, graphHeight]);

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
        d3VelocityDecay={0.3}
        linkColor={() => cssVar("--edge")}
        linkDirectionalArrowLength={4}
        linkDirectionalArrowRelPos={1}
        nodeLabel={(node) =>
          `<strong>${escapeHtml(node.concept.title)}</strong><br/>${escapeHtml(node.concept.area)} · ${
            STATUS_LABELS[node.concept.status]
          }<br/>${escapeHtml(node.concept.summary)}`
        }
        onNodeClick={(node) => onSelect?.(node.concept)}
        nodeCanvasObject={(node, ctx, scale) => {
          const radius = 7;
          const x = node.x ?? 0;
          const y = node.y ?? 0;
          if (node.id === currentKey) {
            ctx.beginPath();
            ctx.arc(x, y, radius + 4, 0, 2 * Math.PI);
            ctx.fillStyle = cssVar("--accent-soft");
            ctx.fill();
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
      </ul>
    </div>
  );
}

function truncate(text: string, length: number): string {
  return text.length > length ? `${text.slice(0, length - 1)}…` : text;
}

function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (ch) => `&#${ch.charCodeAt(0)};`);
}
