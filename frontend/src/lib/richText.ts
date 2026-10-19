// The little formatting the model's text may carry (backend tutor/schemas.py, _FORMAT):
// paragraphs separated by a blank line, and *italics* or **bold**. Nothing else is
// interpreted, so the text can't produce links or HTML.

export interface Span {
  text: string;
  style: "plain" | "em" | "strong";
}

/** Paragraphs: split on blank lines, trimmed, empty ones dropped. */
export function paragraphs(text: string): string[] {
  return text
    .split(/\n[ \t]*\n/)
    .map((p) => p.trim())
    .filter(Boolean);
}

// **bold** or *italic*: no space just inside the stars (so "2 * 3 * 4" stays math), on one
// line, and bounded, so the pattern can't backtrack far whatever the text.
const EMPHASIS = /\*\*(?=\S)([^*\n]{1,200}?)(?<=\S)\*\*|\*(?=\S)([^*\n]{1,200}?)(?<=\S)\*/g;

/** The text as plain, italic and bold spans. */
export function emphasis(text: string): Span[] {
  const spans: Span[] = [];
  let last = 0;
  for (const match of text.matchAll(EMPHASIS)) {
    if (match.index > last) spans.push({ text: text.slice(last, match.index), style: "plain" });
    spans.push(
      match[1] !== undefined
        ? { text: match[1], style: "strong" }
        : { text: match[2], style: "em" },
    );
    last = match.index + match[0].length;
  }
  if (last < text.length) spans.push({ text: text.slice(last), style: "plain" });
  return spans;
}
