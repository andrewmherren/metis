import { describe, expect, it } from "vitest";

import { blocks, inline } from "./markdown";

describe("blocks", () => {
  it("reads headings, paragraphs and lists", () => {
    const text = "*Draft.*\n\n## Who\n\nBy using it\nyou confirm:\n\n- one;\n- two\n  continued.\n";
    expect(blocks(text)).toEqual([
      { kind: "paragraph", text: "*Draft.*" },
      { kind: "heading", level: 2, text: "Who" },
      { kind: "paragraph", text: "By using it you confirm:" },
      { kind: "list", items: ["one;", "two continued."] },
    ]);
  });

  it("starts headings at h2: the page's title is the h1", () => {
    expect(blocks("# Top\n### Deeper")).toEqual([
      { kind: "heading", level: 2, text: "Top" },
      { kind: "heading", level: 3, text: "Deeper" },
    ]);
  });

  it("reads a table without its divider row", () => {
    const text = "| What | Why |\n|---|:---:|\n| A cookie | Your maps |\n";
    expect(blocks(text)).toEqual([
      { kind: "table", header: ["What", "Why"], rows: [["A cookie", "Your maps"]] },
    ]);
  });

  it("ends a paragraph where a list begins", () => {
    expect(blocks("Some text\n- an item")).toEqual([
      { kind: "paragraph", text: "Some text" },
      { kind: "list", items: ["an item"] },
    ]);
  });
});

describe("inline", () => {
  it("finds links, emails and emphasis", () => {
    expect(inline("See the [Privacy Policy](/legal/privacy), **really**, or ask a@b.com.")).toEqual([
      { kind: "text", text: "See the ", style: "plain" },
      { kind: "link", text: "Privacy Policy", href: "/legal/privacy" },
      { kind: "text", text: ", ", style: "plain" },
      { kind: "text", text: "really", style: "strong" },
      { kind: "text", text: ", or ask ", style: "plain" },
      { kind: "link", text: "a@b.com", href: "mailto:a@b.com" },
      { kind: "text", text: ".", style: "plain" },
    ]);
  });

  it("leaves HTML as text", () => {
    expect(inline("<script>x</script>")).toEqual([
      { kind: "text", text: "<script>x</script>", style: "plain" },
    ]);
  });

  it("is quick on hostile text", () => {
    const started = performance.now();
    inline(`${"[".repeat(4000)}${"a@".repeat(4000)}`);
    blocks(`${"| ".repeat(4000)}\n${"- ".repeat(4000)}`);
    expect(performance.now() - started).toBeLessThan(200);
  });
});
