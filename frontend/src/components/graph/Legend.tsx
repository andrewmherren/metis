import type { ReactNode } from "react";

import { LEGEND, STATUS_LABELS, statusColor } from "../statusStyle";

/** What the colors mean, under any view of the map. */
export default function Legend({ children }: { children?: ReactNode }) {
  return (
    <ul className="legend">
      {LEGEND.map((status) => (
        <li key={status}>
          <span className="swatch" style={{ background: statusColor(status) }} />
          {STATUS_LABELS[status]}
        </li>
      ))}
      {children}
    </ul>
  );
}
