import { Fragment } from "react";
import { InlineMarkdown } from "@/components/docs/InlineMarkdown";
import { citationNumber } from "@/data/plan/citations";
import { CITE_RE, getSource } from "@/data/plan/sources";

/** Link to a numbered entry in the plan's source list. */
export function Cite({ id, href = `#source-${id}`, className = "" }: { id: string; href?: string; className?: string }) {
  const source = getSource(id);
  const n = citationNumber(id);
  return (
    <a
      href={href}
      title={`${source.publisher}: ${source.title} (${source.date})`}
      aria-label={`Source ${n}: ${source.publisher}`}
      className={`plan-cite ${className}`}
    >
      {n}
    </a>
  );
}

/** Inline Markdown with [[source-id]] citations turned into numbered links. */
export function CitedText({ text }: { text: string }) {
  // split() on a one-group regex alternates text and captured ids.
  const parts = text.split(CITE_RE);
  // Bold that spans a citation would be cut in half, so close and reopen it.
  let open = false;
  return (
    <>
      {parts.map((part, i) => {
        if (i % 2) return <Cite key={i} id={part} />;
        const marks = (part.match(/\*\*/g) ?? []).length;
        const prefix = open ? "**" : "";
        if (marks % 2) open = !open;
        const body = `${prefix}${part.replace(/\s+$/, (m) => (i < parts.length - 1 ? "" : m))}${open ? "**" : ""}`;
        return <Fragment key={i}>{body === "****" ? null : <InlineMarkdown text={body} />}</Fragment>;
      })}
    </>
  );
}
