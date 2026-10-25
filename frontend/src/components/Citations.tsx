import { Fragment, useState } from "react";

import type { Lesson } from "../api";
import { safeHref } from "../lib/links";
import { emphasis, paragraphs } from "../lib/richText";
import "../styles/citations.css";

type Source = Lesson["sources"][number];

const MARKER = /\[(\d+)\]/g;

/**
 * Text with citation markers like [2] shown as small links to the source (TECH_SPEC D33).
 * The backend guarantees every marker points at a listed source; one that somehow doesn't
 * is shown as plain text.
 */
export function CitedText({ text, sources }: { text: string; sources: Source[] }) {
  // Also *italics* and **bold**, the only formatting the model's text carries (lib/richText).
  return (
    <>
      {emphasis(text).map((span, i) => {
        const inner = cited(span.text, sources, i);
        if (span.style === "strong") return <strong key={i}>{inner}</strong>;
        if (span.style === "em") return <em key={i}>{inner}</em>;
        return <Fragment key={i}>{inner}</Fragment>;
      })}
    </>
  );
}

/** Model text in paragraphs (split on blank lines); a single line break stays one. */
export function RichText({
  text,
  sources,
  lead,
}: {
  text: string;
  sources: Source[];
  lead?: React.ReactNode; // before the first paragraph's text, e.g. "Example:"
}) {
  const parts = paragraphs(text);
  return (
    <>
      {(parts.length ? parts : [""]).map((part, i) => (
        <p key={i} className="rich-text">
          {i === 0 && lead}
          <CitedText text={part} sources={sources} />
        </p>
      ))}
    </>
  );
}

function cited(text: string, sources: Source[], key: number): React.ReactNode[] {
  if (sources.length === 0) return [text];
  const byNumber = new Map(sources.map((s) => [s.number, s]));
  const parts: React.ReactNode[] = [];
  let last = 0;
  for (const match of text.matchAll(MARKER)) {
    const source = byNumber.get(Number(match[1]));
    const href = source && safeHref(source.url);
    if (!source || !href) continue;
    parts.push(text.slice(last, match.index));
    parts.push(
      <sup key={`${key}-${match.index}`} className="cite">
        <a href={href} target="_blank" rel="noopener noreferrer" title={source.title}>
          {source.number}
        </a>
      </sup>,
    );
    last = match.index + match[0].length;
  }
  parts.push(text.slice(last));
  return parts;
}

/** The lesson's sources, numbered as they're cited; grows as replies cite new ones. */
/** The lesson's sources; when the web search for them failed (D88), the button is red and
 * the list says so, so a lesson without citations isn't mistaken for a checked one. */
export function SourcesButton({
  sources,
  failed = false,
}: {
  sources: Source[];
  failed?: boolean;
}) {
  const [open, setOpen] = useState(false);
  if (sources.length === 0 && !failed) return null;
  const count = sources.length || "none";
  return (
    <div className="resources">
      <button
        type="button"
        className={failed ? "secondary sources-failed" : "secondary"}
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        aria-label={`Sources (${count})`}
        title={failed ? "Couldn't look up sources this time" : "Where this lesson's facts come from"}
      >
        🔗<span className="button-label"> Sources</span> ({count})
      </button>
      {open && (
        <div className="flyout card resources-panel" role="dialog" aria-label="Sources">
          <h2>Sources</h2>
          {failed && <p className="sources-failed-note">Couldn't look up sources this time.</p>}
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
          {sources.length > 0 && (
            <p className="muted small">Found by web search; the lesson cites what it used.</p>
          )}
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
