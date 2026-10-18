import { useState } from "react";

import type { Lesson } from "../api";
import { safeHref } from "../lib/links";
import "../styles/citations.css";

type Source = Lesson["sources"][number];

const MARKER = /\[(\d+)\]/g;

/**
 * Text with citation markers like [2] shown as small links to the source (TECH_SPEC D33).
 * The backend guarantees every marker points at a listed source; one that somehow doesn't
 * is shown as plain text.
 */
export function CitedText({ text, sources }: { text: string; sources: Source[] }) {
  if (sources.length === 0) return <>{text}</>;
  const byNumber = new Map(sources.map((s) => [s.number, s]));
  const parts: React.ReactNode[] = [];
  let last = 0;
  for (const match of text.matchAll(MARKER)) {
    const source = byNumber.get(Number(match[1]));
    const href = source && safeHref(source.url);
    if (!source || !href) continue;
    parts.push(text.slice(last, match.index));
    parts.push(
      <sup key={match.index} className="cite">
        <a href={href} target="_blank" rel="noopener noreferrer" title={source.title}>
          {source.number}
        </a>
      </sup>,
    );
    last = match.index + match[0].length;
  }
  parts.push(text.slice(last));
  return <>{parts}</>;
}

/** The lesson's sources, numbered as they're cited; grows as replies cite new ones. */
export function SourcesButton({ sources }: { sources: Source[] }) {
  const [open, setOpen] = useState(false);
  if (sources.length === 0) return null;
  return (
    <div className="resources">
      <button
        type="button"
        className="secondary"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        title="Where this lesson's facts come from"
      >
        🔗 Sources ({sources.length})
      </button>
      {open && (
        <div className="flyout card resources-panel" role="dialog" aria-label="Sources">
          <h2>Sources</h2>
          <ol className="source-list">
            {sources.map((source) => (
              <li key={source.number} value={source.number}>
                {safeHref(source.url) ? (
                  <a href={safeHref(source.url)} target="_blank" rel="noopener noreferrer">
                    {source.title}
                  </a>
                ) : (
                  source.title
                )}
                <div className="muted small">{hostname(source.url)}</div>
              </li>
            ))}
          </ol>
          <p className="muted small">Found by web search; the lesson cites what it used.</p>
        </div>
      )}
    </div>
  );
}

function hostname(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}
