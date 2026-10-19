import { useState } from "react";

import { api, type Curriculum, type LinkSource } from "../api";
import BranchModePicker from "./BranchModePicker";

// How demanding lessons are (TECH_SPEC D28).
const COMPLEXITIES: { value: Curriculum["complexity"]; title: string; description: string }[] = [
  {
    value: "easy",
    title: "Easy",
    description: "Plain words and everyday examples. Short lessons, gentle questions.",
  },
  {
    value: "medium",
    title: "Medium",
    description: "The subject's real terms, more detail per lesson, questions that apply the idea.",
  },
  {
    value: "hard",
    title: "Hard",
    description: "University level: dense and precise, questions about trade-offs and edge cases.",
  },
];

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

/** This map's settings: how branches are chosen and where resource links come from.
 * Account-wide settings (theme, activity log) are in the account menu. */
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

          <h2>Lesson depth</h2>
          <div className="mode-picker" role="radiogroup" aria-label="Lesson depth">
            {COMPLEXITIES.map((option) => (
              <label
                key={option.value}
                className={`mode ${curriculum.complexity === option.value ? "selected" : ""}`}
              >
                <input
                  type="radio"
                  name="complexity"
                  checked={curriculum.complexity === option.value}
                  onChange={async () => {
                    await api.updateSettings(curriculum.id, { complexity: option.value });
                    onChanged();
                  }}
                />
                <strong>{option.title}</strong>
                <span className="muted small">{option.description}</span>
              </label>
            ))}
          </div>
          <p className="muted small">
            Applies from the next lesson; an open lesson offers to be rewritten.
          </p>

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


          <div className="actions">
            <button className="secondary" disabled title="Coming soon">
              Refresh curriculum (coming soon)
            </button>
            {/* On a phone the panel covers the Settings button, so it closes from here too. */}
            <button type="button" onClick={() => setOpen(false)}>
              Done
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
