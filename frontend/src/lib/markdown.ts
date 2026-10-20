// The Markdown the legal documents are written in (backend app/legal/texts, TECH_SPEC D67):
// headings, paragraphs, bullet lists, tables, **bold**, *italic*, [links](/legal/...) and
// email addresses. Only what those files use. Nothing here becomes HTML: the page renders
// these pieces as React elements, so a document can't inject markup.

import { emphasis, type Span } from "./richText";

export type Block =
  | { kind: "heading"; level: 2 | 3; text: string }
  | { kind: "paragraph"; text: string }
  | { kind: "list"; items: string[] }
  | { kind: "table"; header: string[]; rows: string[][] };

export type Inline =
  | { kind: "text"; text: string; style: Span["style"] }
  | { kind: "link"; text: string; href: string };

const BULLET = /^[-*] /;

/** The document's blocks, in order. A list item's indented next line continues it. */
export function blocks(markdown: string): Block[] {
  const lines = markdown.replace(/\r\n/g, "\n").split("\n");
  const out: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();
    if (!trimmed) {
      i++;
    } else if (trimmed.startsWith("#")) {
      const hashes = trimmed.length - trimmed.replace(/^#+/, "").length;
      // The page's own title is the h1, so a document's headings start at h2.
      out.push({ kind: "heading", level: hashes >= 3 ? 3 : 2, text: trimmed.slice(hashes).trim() });
      i++;
    } else if (BULLET.test(line)) {
      const items: string[] = [];
      while (i < lines.length && (BULLET.test(lines[i]) || continues(lines[i], items))) {
        if (BULLET.test(lines[i])) items.push(lines[i].slice(2).trim());
        else items[items.length - 1] += ` ${lines[i].trim()}`;
        i++;
      }
      out.push({ kind: "list", items });
    } else if (trimmed.startsWith("|")) {
      const rows: string[][] = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) rows.push(cells(lines[i++]));
      const [header = [], ...rest] = rows;
      out.push({ kind: "table", header, rows: rest.filter((row) => !isDivider(row)) });
    } else {
      const text: string[] = [];
      while (i < lines.length && lines[i].trim() && !startsBlock(lines[i])) {
        text.push(lines[i++].trim());
      }
      out.push({ kind: "paragraph", text: text.join(" ") });
    }
  }
  return out;
}

function continues(line: string, items: string[]): boolean {
  return items.length > 0 && /^\s+\S/.test(line);
}

function startsBlock(line: string): boolean {
  const trimmed = line.trim();
  return trimmed.startsWith("#") || trimmed.startsWith("|") || BULLET.test(line);
}

function cells(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split("|")
    .map((cell) => cell.trim());
}

function isDivider(row: string[]): boolean {
  return row.every((cell) => /^:?-{3,}:?$/.test(cell));
}

// A [link](target), or an email address. Bounded, so neither can backtrack far.
const LINK = /\[([^\]\n]{1,200})\]\(([^)\s]{1,500})\)|([\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){1,4})/g;

/** A line's text as links and plain, italic and bold spans. */
export function inline(text: string): Inline[] {
  const out: Inline[] = [];
  let last = 0;
  const plain = (part: string) =>
    emphasis(part).forEach((span) => out.push({ kind: "text", ...span }));
  for (const match of text.matchAll(LINK)) {
    plain(text.slice(last, match.index));
    if (match[3] !== undefined) {
      out.push({ kind: "link", text: match[3], href: `mailto:${match[3]}` });
    } else {
      out.push({ kind: "link", text: match[1], href: match[2] });
    }
    last = match.index + match[0].length;
  }
  plain(text.slice(last));
  return out;
}
