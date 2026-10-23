import { useLayoutEffect, useRef, useState } from "react";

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

// How due reviews are spread through the day (TECH_SPEC D73).
const REVIEW_MODES: { value: Curriculum["review_mode"]; title: string; description: string }[] = [
  {
    value: "between_lessons",
    title: "Between lessons",
    description: "One review, then a lesson, then the next review.",
  },
  {
    value: "all_at_once",
    title: "All at once",
    description: "Every review that's due first, then new lessons.",
  },
];
type ReviewLimit = 0 | 3 | 5 | 10;
const REVIEW_LIMITS: ReviewLimit[] = [3, 5, 10, 0]; // 0: no limit

interface Props {
  curriculum: Curriculum;
  onChanged: () => void;
}

/** This map's settings: how branches are chosen and where resource links come from.
 * Account-wide settings (theme, activity log) are in the account menu. */
export default function SettingsFlyout({ curriculum, onChanged }: Props) {
  const [open, setOpen] = useState(false);
  const panel = useRef<HTMLDivElement>(null);

  // The map card hides its overflow (it never scrolls, D37), so the panel takes the height
  // left between its top and the card's bottom (or the screen's) and scrolls within it.
  useLayoutEffect(() => {
    const element = panel.current;
    if (!open || !element || getComputedStyle(element).position === "fixed") return; // phone: CSS
    const card = element.closest(".map-panel")?.getBoundingClientRect().bottom ?? Infinity;
    const bottom = Math.min(window.innerHeight, card);
    element.style.maxHeight = `${Math.max(160, bottom - element.getBoundingClientRect().top - 12)}px`;
  }, [open]);

  return (
    <div className="settings">
      <button className="secondary" onClick={() => setOpen(!open)} aria-expanded={open}>
        ⚙ Settings
      </button>
      {open && (
        <div className="flyout card" ref={panel}>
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

          <h2>Reviews</h2>
          <div className="mode-picker" role="radiogroup" aria-label="Reviews">
            {REVIEW_MODES.map((option) => (
              <label
                key={option.value}
                className={`mode ${curriculum.review_mode === option.value ? "selected" : ""}`}
              >
                <input
                  type="radio"
                  name="review-mode"
                  checked={curriculum.review_mode === option.value}
                  onChange={async () => {
                    await api.updateSettings(curriculum.id, { review_mode: option.value });
                    onChanged();
                  }}
                />
                <strong>{option.title}</strong>
                <span className="muted small">{option.description}</span>
              </label>
            ))}
          </div>
          <label className="small review-limit">
            At most{" "}
            <select
              value={curriculum.review_limit}
              onChange={async (e) => {
                const limit = Number(e.target.value) as ReviewLimit;
                await api.updateSettings(curriculum.id, { review_limit: limit });
                onChanged();
              }}
            >
              {REVIEW_LIMITS.map((limit) => (
                <option key={limit} value={limit}>
                  {limit === 0 ? "no limit" : limit}
                </option>
              ))}
            </select>{" "}
            reviews a day
          </label>
          <p className="muted small">
            Reviews bring back ideas you've learned just as they start to fade. The ones you're
            likeliest to have forgotten come first.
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
