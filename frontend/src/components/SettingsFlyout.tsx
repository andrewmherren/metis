import { useState } from "react";

import { api, type Curriculum, type LinkSource } from "../api";
import { setThemeChoice, type ThemeChoice, themeChoice } from "../theme";
import BranchModePicker from "./BranchModePicker";

const LINK_SOURCES: { value: LinkSource; title: string; description: string }[] = [
  {
    value: "search",
    title: "Search links",
    description: "Web searches for good material. Always work, one click further away.",
  },
  {
    value: "model",
    title: "Suggested articles",
    description: "Specific pages the AI suggests. More direct, but occasionally out of date.",
  },
];

interface Props {
  curriculum: Curriculum;
  onChanged: () => void;
}

/** Settings: how branches are chosen, resource links, appearance (and, later, refreshing). */
export default function SettingsFlyout({ curriculum, onChanged }: Props) {
  const [open, setOpen] = useState(false);

  return (
    <div className="settings">
      <button className="secondary" onClick={() => setOpen(!open)} aria-expanded={open}>
        ⚙ Settings
      </button>
      {open && (
        <div className="flyout card">
          <h2>Choosing your path</h2>
          <BranchModePicker
            value={curriculum.branch_mode}
            onChange={async (mode) => {
              await api.updateSettings(curriculum.id, { branch_mode: mode });
              onChanged();
            }}
          />
          <p className="muted small">You can always click any idea on the map to go there.</p>

          <h2>Links in "Resources"</h2>
          <div className="mode-picker" role="radiogroup">
            {LINK_SOURCES.map((option) => (
              <label
                key={option.value}
                className={`mode ${curriculum.resource_links === option.value ? "selected" : ""}`}
              >
                <input
                  type="radio"
                  name="resource-links"
                  checked={curriculum.resource_links === option.value}
                  onChange={async () => {
                    await api.updateSettings(curriculum.id, { resource_links: option.value });
                    onChanged();
                  }}
                />
                <strong>{option.title}</strong>
                <span className="muted small">{option.description}</span>
              </label>
            ))}
          </div>
          <h2>Appearance</h2>
          <ThemePicker />

          <button className="secondary" disabled title="Coming soon">
            Refresh curriculum (coming soon)
          </button>
        </div>
      )}
    </div>
  );
}

const THEMES: { value: ThemeChoice; title: string }[] = [
  { value: "system", title: "Match my device" },
  { value: "light", title: "Light" },
  { value: "dark", title: "Dark" },
];

/** Light or dark colors; remembered in this browser, for every map (dev note #205). */
function ThemePicker() {
  const [choice, setChoice] = useState(themeChoice);
  return (
    <div className="mode-switch" role="radiogroup" aria-label="Theme">
      {THEMES.map((theme) => (
        <button
          key={theme.value}
          type="button"
          role="radio"
          aria-checked={choice === theme.value}
          className={choice === theme.value ? "active" : ""}
          onClick={() => {
            setThemeChoice(theme.value);
            setChoice(theme.value);
          }}
        >
          {theme.title}
        </button>
      ))}
    </div>
  );
}
