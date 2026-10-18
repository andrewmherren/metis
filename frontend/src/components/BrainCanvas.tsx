import { useEffect, useRef } from "react";

import { cssVar } from "./statusStyle";

/**
 * The start screen's brain (TECH_SPEC D30): a network of nodes shaped like a brain on a
 * branching stem, a hint of the knowledge graph inside. It turns slowly; the mouse moves
 * through it like something with weight, nudging nearby nodes, which spring back home. Each
 * node also drifts a little on its own, so it feels alive. Plain canvas + a little 3D math:
 * no 3D library for one decoration.
 */

interface Node {
  home: [number, number, number]; // position in the brain's own frame (about -1..1)
  phase: number; // its own drift timing
  ox: number; // displacement on screen, from the mouse
  oy: number;
  vx: number;
  vy: number;
  hub: boolean; // a brighter node, like a concept
}

const NODE_COUNT = 300;
const NEIGHBORS = 3;
const LINK_DISTANCE = 0.34;
const TURN_SPEED = 0.12; // radians a second
const TILT = 0.28; // looking slightly down on it
const SPRING = 0.045; // pull back home
const FRICTION = 0.86; // how quickly a nudge dies away
const MOUSE_RADIUS = 90; // px
const MOUSE_PUSH = 1.3; // kept small: just enough to show it responds

export default function BrainCanvas({ className }: { className?: string }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    const { nodes, links } = buildBrain();
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const mouse = { x: -1e4, y: -1e4, vx: 0, vy: 0 };
    let width = 0;
    let height = 0;
    let frame = 0;
    let last = performance.now();
    let angle = 0.6;

    const resize = () => {
      const rect = canvas.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      width = rect.width;
      height = rect.height;
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    const observer = new ResizeObserver(resize);
    observer.observe(canvas);
    resize();

    const onMove = (event: PointerEvent) => {
      const rect = canvas.getBoundingClientRect();
      const x = event.clientX - rect.left;
      const y = event.clientY - rect.top;
      if (mouse.x > -1e3) {
        mouse.vx = x - mouse.x;
        mouse.vy = y - mouse.y;
      }
      mouse.x = x;
      mouse.y = y;
    };
    const onLeave = () => {
      mouse.x = mouse.y = -1e4;
    };
    window.addEventListener("pointermove", onMove);
    canvas.addEventListener("pointerleave", onLeave);

    const draw = (now: number) => {
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      if (!reducedMotion) angle += dt * TURN_SPEED;
      const t = now / 1000;
      const accent = cssVar("--accent");
      const glow = cssVar("--node-learning");
      // The shape runs from about +1.15 (the top of the brain) to -1.3 (the stem's roots).
      const scale = Math.min(width * 0.36, height / 2.7);
      const cx = width / 2;
      const cy = height / 2 - 0.08 * scale;
      const cos = Math.cos(angle);
      const sin = Math.sin(angle);
      const cosT = Math.cos(TILT);
      const sinT = Math.sin(TILT);

      // Project every node: rotate, tilt, drift, perspective; then the mouse's nudge.
      const screen = nodes.map((node) => {
        const drift = reducedMotion ? 0 : 0.012;
        const hx = node.home[0] + drift * Math.sin(t * 0.7 + node.phase);
        const hy = node.home[1] + drift * Math.sin(t * 0.9 + node.phase * 1.7);
        const hz = node.home[2] + drift * Math.sin(t * 0.8 + node.phase * 2.3);
        const x = hx * cos + hz * sin;
        const z0 = -hx * sin + hz * cos;
        const y = hy * cosT - z0 * sinT;
        const z = hy * sinT + z0 * cosT;
        const perspective = 3 / (3 + z);
        const sx = cx + x * scale * perspective;
        const sy = cy - y * scale * perspective;

        if (!reducedMotion) {
          const dx = sx + node.ox - mouse.x;
          const dy = sy + node.oy - mouse.y;
          const distance = Math.hypot(dx, dy);
          if (distance < MOUSE_RADIUS && distance > 0.001) {
            const falloff = (1 - distance / MOUSE_RADIUS) ** 2;
            node.vx += (dx / distance) * falloff * MOUSE_PUSH + mouse.vx * 0.03 * falloff;
            node.vy += (dy / distance) * falloff * MOUSE_PUSH + mouse.vy * 0.03 * falloff;
          }
          node.vx = (node.vx - node.ox * SPRING) * FRICTION;
          node.vy = (node.vy - node.oy * SPRING) * FRICTION;
          node.ox += node.vx;
          node.oy += node.vy;
        }
        return { x: sx + node.ox, y: sy + node.oy, depth: (1 - z) / 2 }; // depth: 0 far, 1 near
      });
      mouse.vx *= 0.8;
      mouse.vy *= 0.8;

      ctx.clearRect(0, 0, width, height);
      ctx.lineWidth = 0.8;
      ctx.strokeStyle = accent;
      for (const [a, b] of links) {
        const p = screen[a];
        const q = screen[b];
        ctx.globalAlpha = 0.08 + 0.3 * ((p.depth + q.depth) / 2);
        ctx.beginPath();
        ctx.moveTo(p.x, p.y);
        ctx.lineTo(q.x, q.y);
        ctx.stroke();
      }
      ctx.shadowColor = glow;
      for (let i = 0; i < nodes.length; i++) {
        const p = screen[i];
        const hub = nodes[i].hub;
        ctx.globalAlpha = 0.3 + 0.7 * p.depth;
        ctx.shadowBlur = hub ? 12 : 4;
        ctx.fillStyle = hub ? glow : accent;
        ctx.beginPath();
        ctx.arc(p.x, p.y, (hub ? 2.6 : 1.3) + 1.2 * p.depth, 0, 2 * Math.PI);
        ctx.fill();
      }
      ctx.shadowBlur = 0;
      ctx.globalAlpha = 1;
      frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);

    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      window.removeEventListener("pointermove", onMove);
      canvas.removeEventListener("pointerleave", onLeave);
    };
  }, []);

  return <canvas ref={canvasRef} className={className} aria-hidden />;
}

/** Points on and inside a brain shape, a branching stem below, linked to near neighbors. */
function buildBrain(): { nodes: Node[]; links: [number, number][] } {
  const random = seeded(7);
  const homes: [number, number, number][] = [];

  // Two hemispheres: an egg shape (long front to back), split at the midline, flattened
  // underneath, its surface rippled like folds.
  while (homes.length < NODE_COUNT - 30) {
    const u = random() * 2 - 1;
    const theta = random() * 2 * Math.PI;
    const s = Math.sqrt(1 - u * u);
    let [x, y, z] = [s * Math.cos(theta), u, s * Math.sin(theta)];
    const shell = random() < 0.78 ? 0.9 + random() * 0.1 : 0.35 + random() * 0.5;
    const folds = 1 + 0.05 * Math.sin(7 * theta) * Math.sin(5 * u * Math.PI) + 0.03 * Math.sin(13 * theta + u);
    x *= 1.25 * shell * folds;
    y *= 0.9 * shell * folds;
    z *= 1.0 * shell * folds;
    if (y < -0.32) y = -0.32 + (y + 0.32) * 0.45; // flatter underneath
    z += z >= 0 ? 0.07 : -0.07; // the gap between hemispheres
    homes.push([x, y + 0.15, z]);
  }

  // The stem: a trunk down from the base, branching like roots of a tree.
  const stem: [number, number, number][] = [];
  for (let i = 0; i < 10; i++) stem.push([-0.15 - i * 0.03, -0.25 - i * 0.11, 0]);
  for (const side of [-1, 1]) {
    for (let i = 1; i <= 5; i++) stem.push([-0.2 - i * 0.12, -0.55 - i * 0.07, side * i * 0.07]);
    for (let i = 1; i <= 5; i++) stem.push([-0.35 + i * 0.1, -0.85 - i * 0.05, side * i * 0.05]);
  }
  homes.push(...stem);

  const nodes: Node[] = homes.map((home) => ({
    home,
    phase: random() * Math.PI * 2,
    ox: 0,
    oy: 0,
    vx: 0,
    vy: 0,
    hub: random() < 0.07,
  }));

  const links = new Set<string>();
  homes.forEach((p, i) => {
    homes
      .map((q, j) => ({ j, d: Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]) }))
      .filter(({ j, d }) => j !== i && d < LINK_DISTANCE)
      .sort((a, b) => a.d - b.d)
      .slice(0, NEIGHBORS)
      .forEach(({ j }) => links.add(i < j ? `${i}:${j}` : `${j}:${i}`));
  });
  return {
    nodes,
    links: [...links].map((key) => key.split(":").map(Number) as [number, number]),
  };
}

/** A small deterministic random generator, so the brain is the same every visit. */
function seeded(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state * 1664525 + 1013904223) % 4294967296;
    return state / 4294967296;
  };
}
