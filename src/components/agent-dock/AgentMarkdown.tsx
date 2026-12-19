import { useMemo } from "react";
import { InlineMarkdown } from "@/components/docs/InlineMarkdown";
import { parseMarkdown } from "@/data/docs-markdown";

/** A reply's Markdown, through the docs parser (React elements only, no HTML or images). */
export function AgentMarkdown({ text }: { text: string }) {
  const blocks = useMemo(() => parseMarkdown(text), [text]);
  return (
    <div className="space-y-2.5 break-words">
      {blocks.map((b, i) => {
        switch (b.type) {
          case "code":
            return (
              <pre key={i} className="overflow-x-auto rounded-inner border bg-terminal-bg px-3 py-2 font-mono text-xs leading-relaxed text-terminal-fg">
                {b.content}
              </pre>
            );
          case "list": {
            const items = b.items?.map((item, j) => (
              <li key={j}>
                <InlineMarkdown text={item} />
              </li>
            ));
            return b.ordered ? (
              <ol key={i} start={b.start} className="list-decimal space-y-1 pl-5">{items}</ol>
            ) : (
              <ul key={i} className="list-disc space-y-1 pl-5 marker:text-muted-foreground">{items}</ul>
            );
          }
          case "table":
            return (
              <div key={i} className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b">
                      {b.columns?.map((c, j) => (
                        <th key={j} className="py-1.5 pr-3 font-medium"><InlineMarkdown text={c} /></th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {b.rows?.map((row, j) => (
                      <tr key={j} className="border-b last:border-0">
                        {row.map((cell, k) => (
                          <td key={k} className="py-1.5 pr-3 align-top"><InlineMarkdown text={cell} /></td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            );
          case "heading":
            return <p key={i} className="font-semibold"><InlineMarkdown text={b.content} /></p>;
          default:
            return <p key={i}><InlineMarkdown text={b.content} /></p>;
        }
      })}
    </div>
  );
}
