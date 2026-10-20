import { useEffect, useState } from "react";

import { api, type LessonResources, type LinkSource } from "../api";
import { safeHref } from "../lib/links";
import "../styles/resources.css";

/**
 * Practice ideas and links for going further (TECH_SPEC D23). Fetched in the
 * background when a lesson opens; the button draws attention once there's something to see.
 */
export default function ResourcesButton({
  lessonId,
  source,
}: {
  lessonId: string;
  source: LinkSource; // the parent re-keys on change, which refetches
}) {
  const [resources, setResources] = useState<LessonResources | null>(null);
  const [open, setOpen] = useState(false);
  const [seen, setSeen] = useState(false);

  // Keyed by lesson and link source by the parent, so state starts fresh for each.
  useEffect(() => {
    let cancelled = false;
    api
      .lessonResources(lessonId)
      .then((loaded) => !cancelled && setResources(loaded))
      .catch(() => undefined); // optional extra: no error state needed
    return () => {
      cancelled = true;
    };
  }, [lessonId, source]);

  if (!resources) return null;

  return (
    <div className="resources">
      <button
        type="button"
        className={`secondary ${seen ? "" : "attention"}`}
        onClick={() => {
          setOpen(!open);
          setSeen(true);
        }}
        aria-expanded={open}
        aria-label="Resources"
        title="Practice ideas and links to read more"
      >
        📚<span className="button-label"> Resources</span>
      </button>
      {open && (
        <div className="flyout card resources-panel">
          {resources.practice_ideas.length > 0 && (
            <>
              <h2>Try this</h2>
              <ul>
                {resources.practice_ideas.map((idea) => (
                  <li key={idea}>{idea}</li>
                ))}
              </ul>
            </>
          )}
          {resources.links.length > 0 && (
            <>
              <h2>Go further</h2>
              <ul className="resource-links">
                {resources.links.map((link) => (
                  <li key={link.url}>
                    <a href={safeHref(link.url)} target="_blank" rel="noopener noreferrer">
                      {link.title}
                    </a>
                    {link.kind === "search" && <span className="muted small"> (search)</span>}
                    <div className="muted small">{link.why}</div>
                  </li>
                ))}
              </ul>
            </>
          )}
          {resources.source === "model" && (
            <p className="muted small">Suggested by the AI; a link may occasionally be out of date.</p>
          )}
        </div>
      )}
    </div>
  );
}
