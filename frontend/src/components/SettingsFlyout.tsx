import { type ReactNode, useLayoutEffect, useRef, useState } from "react";

import { api, type BranchMode, type Curriculum, type LinkSource } from "../api";

interface Option<T> {
  value: T;
  title: string;
  description: string; // one line, shown under the switch for the chosen option
}

// Choosing the path at a fork (TECH_SPEC D17).
const BRANCH_MODES: Option<BranchMode>[] = [
  {
    value: "branch",
    title: "One branch at a time",
    description: "Pick a branch, then follow it until it's done.",
  },
  {
    value: "fork",
    title: "Every fork",
    description: "Choose each time an idea opens more than one way on.",
  },
];

// How demanding lessons are (TECH_SPEC D28).
const COMPLEXITIES: Option<Curriculum["complexity"]>[] = [
  { value: "easy", title: "Easy", description: "Plain words, short lessons, gentle questions." },
  {
    value: "medium",
    title: "Medium",
    description: "The subject's real terms, questions that apply the idea.",
  },
  {
    value: "hard",
    title: "Hard",
    description: "University level: trade-offs and edge cases.",
  },
];

// How due reviews are spread through the day (TECH_SPEC D73).
const REVIEW_MODES: Option<Curriculum["review_mode"]>[] = [
  {
    value: "between_lessons",
    title: "Between lessons",
    description: "One review, then a lesson, then the next.",
  },
  {
    value: "all_at_once",
    title: "All at once",
    description: "Every review that's due first, then lessons.",
  },
];
type ReviewLimit = 0 | 3 | 5 | 10;
const REVIEW_LIMITS: ReviewLimit[] = [3, 5, 10, 0]; // 0: no limit

// Where the links under Resources come from (TECH_SPEC D23).
const LINK_SOURCES: Option<LinkSource>[] = [
  {
    value: "search",
    title: "Search links",
    description: "Web searches: always work, one click further.",
  },
  {
    value: "model",
    title: "Suggested pages",
    description: "Pages the AI picks: direct, sometimes out of date.",
  },
];

interface Props {
  curriculum: Curriculum;
  onChanged: () => void;
}

/** This map's settings, one compact row each so they all show at once. Account-wide
 * settings (theme, activity log) are in the account menu. */
export default function SettingsFlyout({ curriculum, onChanged }: Props) {
  const [open, setOpen] = useState(false);
  const panel = useRef<HTMLDivElement>(null);

  // The map card hides its overflow (it never scrolls, D37). On a very short screen the
  // panel takes the height left above the card's bottom and scrolls rather than being cut off.
  useLayoutEffect(() => {
    const element = panel.current;
    if (!open || !element || getComputedStyle(element).position === "fixed") return; // phone: CSS
    const card = element.closest(".map-panel")?.getBoundingClientRect().bottom ?? Infinity;
    const bottom = Math.min(window.innerHeight, card);
    element.style.maxHeight = `${Math.max(160, bottom - element.getBoundingClientRect().top - 12)}px`;
  }, [open]);

  const save = async (change: Parameters<typeof api.updateSettings>[1]) => {
    await api.updateSettings(curriculum.id, change);
    onChanged();
  };

  return (
    <div className="settings">
      <button className="secondary" onClick={() => setOpen(!open)} aria-expanded={open}>
        ⚙ Settings
      </button>
      {open && (
        <div className="flyout card course-settings" ref={panel}>
          <Setting
            label="Choosing your path"
            options={BRANCH_MODES}
            value={curriculum.branch_mode}
            onChange={(branch_mode) => save({ branch_mode })}
          />
          <Setting
            label="Lesson depth"
            options={COMPLEXITIES}
            value={curriculum.complexity}
            onChange={(complexity) => save({ complexity })}
          />
          <Setting
            label="Reviews"
            options={REVIEW_MODES}
            value={curriculum.review_mode}
            onChange={(review_mode) => save({ review_mode })}
          >
            <label className="small">
              at most{" "}
              <select
                value={curriculum.review_limit}
                onChange={(e) => save({ review_limit: Number(e.target.value) as ReviewLimit })}
              >
                {REVIEW_LIMITS.map((limit) => (
                  <option key={limit} value={limit}>
                    {limit === 0 ? "no limit" : limit}
                  </option>
                ))}
              </select>{" "}
              a day
            </label>
          </Setting>
          <Setting
            label="Links in Resources"
            options={LINK_SOURCES}
            value={curriculum.resource_links}
            onChange={(resource_links) => save({ resource_links })}
          />
          {/* On a phone the panel covers the Settings button, so it closes from here too. */}
          <div className="actions">
            <button type="button" onClick={() => setOpen(false)}>
              Done
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

/** One setting: a label, a switch between its options (anything else, such as the review
 * limit, beside it), and the chosen option's one-line description. */
function Setting<T extends string>({
  label,
  options,
  value,
  onChange,
  children,
}: {
  label: string;
  options: Option<T>[];
  value: T;
  onChange: (value: T) => void;
  children?: ReactNode;
}) {
  return (
    <section className="setting">
      <h2>{label}</h2>
      <div className="setting-row">
        <div className="mode-switch" role="radiogroup" aria-label={label}>
          {options.map((option) => (
            <button
              key={option.value}
              type="button"
              role="radio"
              aria-checked={value === option.value}
              className={value === option.value ? "active" : ""}
              onClick={() => onChange(option.value)}
            >
              {option.title}
            </button>
          ))}
        </div>
        {children}
      </div>
      <p className="muted small">{options.find((o) => o.value === value)?.description}</p>
    </section>
  );
}
