import { useEffect, useState } from "react";

import { onUpdating } from "../api";

/** Shown while requests wait for the app to come back from a deploy (TECH_SPEC D66). */
export default function UpdatingBanner() {
  const [updating, setUpdating] = useState(false);
  useEffect(() => onUpdating(setUpdating), []);
  if (!updating) return null;
  return (
    <div className="updating-banner" role="status">
      <span className="spinner" aria-hidden /> {import.meta.env.VITE_APP_NAME} is updating.
      We'll carry on in a moment; what you've typed is safe.
    </div>
  );
}
