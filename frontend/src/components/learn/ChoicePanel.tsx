import type { Concept } from "../../api";

interface Props {
  options: Concept[];
  suggested: string | null;
  reason: string | null;
  titles: Map<string, string>;
  showSuggestion: boolean;
  onSuggest: () => void;
  onHover: (key: string | null) => void; // shows the option on the map
  onChoose: (option: Concept) => void;
}

/** A fork in the map: the learner picks a direction, with an optional suggestion (D24). */
export default function ChoicePanel({
  options,
  suggested,
  reason,
  titles,
  showSuggestion,
  onSuggest,
  onHover,
  onChoose,
}: Props) {
  return (
    <div className="card">
      <div className="lesson-header">
        <h1>Which way next?</h1>
        {suggested && (
          <button className="secondary" onClick={onSuggest}>
            ✨ Suggest a path
          </button>
        )}
      </div>
      <p className="muted">
        A few directions open up from here. Pick the one that interests you most.
      </p>
      {showSuggestion && reason && (
        <p className="note small">
          <strong>Suggested: </strong>
          {titles.get(suggested ?? "")}. {reason}
        </p>
      )}
      <div className="choices">
        {options.map((option) => (
          <button
            key={option.key}
            className={`choice ${showSuggestion && option.key === suggested ? "suggested" : ""}`}
            onMouseEnter={() => onHover(option.key)}
            onMouseLeave={() => onHover(null)}
            onFocus={() => onHover(option.key)}
            onBlur={() => onHover(null)}
            onClick={() => onChoose(option)}
          >
            <span className="eyebrow">{option.area}</span>
            <strong>{option.title}</strong>
            {option.tags.length > 0 && (
              <span className="tags">
                {option.tags.map((tag) => (
                  <span
                    key={tag.code}
                    className={`tag ${tag.code === "elective" ? "muted-tag" : ""}`}
                  >
                    {tag.label}
                  </span>
                ))}
              </span>
            )}
            <span className="muted small">{option.why_it_matters}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
