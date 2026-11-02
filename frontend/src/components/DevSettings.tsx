import { useState } from "react";

import { useAccount } from "../account";
import { api, type Me } from "../api";

type Options = NonNullable<Me["dev_options"]>;

const MAP_VIEW_NAMES: Record<string, { title: string; detail: string }> = {
  fit: { title: "Whole map", detail: "Fit everything in the panel." },
  focus: {
    title: "Follow my place",
    detail: "Centered on the current idea, zoomed in to read the labels.",
  },
  layers: {
    title: "Levels",
    detail: "Foundations at the top, each idea below what it builds on; labels readable.",
  },
};

/** Dev settings (TECH_SPEC D57): alternatives to try before one becomes everyone's default.
 * Saved on the account; only for those the dev_settings feature is on for. AI models and web
 * search are set per user by an admin instead (D96). */
export default function DevSettings({ options }: { options: Options }) {
  const account = useAccount();
  const [status, setStatus] = useState<string | null>(null);

  async function change(patch: Parameters<typeof api.setDevOptions>[0]) {
    try {
      await api.setDevOptions(patch);
      await account.refresh();
      setStatus("Saved.");
    } catch (err) {
      setStatus((err as Error).message);
    }
  }

  return (
    <section className="card">
      <p className="muted small">
        Alternatives to try before one becomes everyone's default. They follow your account.
      </p>

      <fieldset className="admin-group">
        <legend>Map graph</legend>
        <p className="muted small">
          How the map is drawn while it's made, when you review it, and on a course's Graph tab.
        </p>
        {options.map_views.map((view) => (
          <label key={view} className="admin-knob">
            <input
              type="radio"
              name="map-view"
              checked={options.map_view === view}
              onChange={() => void change({ map_view: view })}
            />{" "}
            <strong>{MAP_VIEW_NAMES[view]?.title ?? view}</strong>
            <span className="muted small"> {MAP_VIEW_NAMES[view]?.detail}</span>
          </label>
        ))}
      </fieldset>

      {status && <p className="muted small">{status}</p>}
    </section>
  );
}
