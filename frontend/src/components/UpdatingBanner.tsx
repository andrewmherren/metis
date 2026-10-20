import { useEffect, useState } from "react";

import { onUpdating } from "../api";

/** Shown while requests wait for the API to come back, usually from a deploy (TECH_SPEC
 * D66). Only when it really can't be reached: a dropped connection alone doesn't show it. */
export default function UpdatingBanner() {
  const [updating, setUpdating] = useState(false);
  useEffect(() => onUpdating(setUpdating), []);
  if (!updating) return null;
  return (
    <div className="updating-banner" role="status">
      <span className="spinner" aria-hidden /> Can't reach {import.meta.env.VITE_APP_NAME}: it's
      probably updating. We'll carry on when it's back; what you've typed is safe.
    </div>
  );
}
