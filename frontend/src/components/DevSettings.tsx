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
    detail: "Foundations at the top, each idea below what it builds on; scrolls, labels readable.",
  },
  outline: {
    title: "Outline",
    detail: "Each branch as a list, in teaching order, with what each idea builds on.",
  },
};

const PROFILE_DETAILS: Record<string, string> = {
  mixed: "The smart model where mistakes matter (maps, lessons, grading), the fast one elsewhere.",
  smart: "The smart model for everything: best quality, slowest and dearest.",
  fast: "The fast model for everything: quickest and cheapest.",
};

/** Dev settings (TECH_SPEC D57): alternatives to try before one becomes everyone's default.
 * Saved on the account; only for those the dev_settings feature is on for. */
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
      <h2>Dev settings</h2>
      <p className="muted small">
        Alternatives to try before one becomes everyone's default. They follow your account.
      </p>

      <fieldset className="admin-group">
        <legend>Map view</legend>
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

      <fieldset className="admin-group">
        <legend>AI models</legend>
        {[null, ...options.profiles].map((profile) => (
          <label key={profile ?? "default"} className="admin-knob">
            <input
              type="radio"
              name="model-profile"
              checked={options.model_profile === profile}
              onChange={() => void change({ model_profile: profile ?? "default" })}
            />{" "}
            <strong>{profile ?? `The default (${options.default_profile})`}</strong>
            {profile && <span className="muted small"> {PROFILE_DETAILS[profile]}</span>}
          </label>
        ))}
      </fieldset>
      <fieldset className="admin-group">
        <legend>Course advisor</legend>
        <label className="admin-knob">
          <input
            type="checkbox"
            checked={options.advisor_search}
            onChange={(e) => void change({ advisor_search: e.target.checked })}
          />{" "}
          <strong>May search the web</strong>
          <span className="muted small">
            {" "}
            When it's unsure of a fact, it looks it up and cites the pages. Slower and dearer.
          </span>
        </label>
      </fieldset>
      {status && <p className="muted small">{status}</p>}
    </section>
  );
}
