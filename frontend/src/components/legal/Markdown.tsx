import { Fragment } from "react";
import { Link } from "react-router";

import { blocks, inline } from "../../lib/markdown";
import { safeHref } from "../../lib/links";

/** A legal document's text (TECH_SPEC D67), as React elements: see lib/markdown. */
export default function Markdown({ text }: { text: string }) {
  return (
    <>
      {blocks(text).map((block, i) => {
        switch (block.kind) {
          case "heading":
            return block.level === 2 ? (
              <h2 key={i}>
                <Inline text={block.text} />
              </h2>
            ) : (
              <h3 key={i}>
                <Inline text={block.text} />
              </h3>
            );
          case "paragraph":
            return (
              <p key={i}>
                <Inline text={block.text} />
              </p>
            );
          case "list":
            return (
              <ul key={i}>
                {block.items.map((item, j) => (
                  <li key={j}>
                    <Inline text={item} />
                  </li>
                ))}
              </ul>
            );
          case "table":
            return (
              <div key={i} className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      {block.header.map((cell, j) => (
                        <th key={j}>
                          <Inline text={cell} />
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {block.rows.map((row, j) => (
                      <tr key={j}>
                        {row.map((cell, k) => (
                          <td key={k}>
                            <Inline text={cell} />
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            );
        }
      })}
    </>
  );
}

function Inline({ text }: { text: string }) {
  return (
    <>
      {inline(text).map((part, i) => {
        if (part.kind === "link") return <DocumentLink key={i} text={part.text} href={part.href} />;
        if (part.style === "strong") return <strong key={i}>{part.text}</strong>;
        if (part.style === "em") return <em key={i}>{part.text}</em>;
        return <Fragment key={i}>{part.text}</Fragment>;
      })}
    </>
  );
}

/** Another document stays in the app; email and web addresses open as usual; anything
 * else is shown as text. */
function DocumentLink({ text, href }: { text: string; href: string }) {
  if (href.startsWith("/") && !href.startsWith("//")) return <Link to={href}>{text}</Link>;
  if (href.startsWith("mailto:")) return <a href={href}>{text}</a>;
  const web = safeHref(href);
  if (!web) return <>{text}</>;
  return (
    <a href={web} target="_blank" rel="noopener noreferrer">
      {text}
    </a>
  );
}
