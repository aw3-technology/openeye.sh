import { plan, type PlanBlock } from "./content";
import { edgeSoftware2026, visionMarket2026 } from "./facts";
import { CITE_RE, getSource, type SourceId } from "./sources";

function texts(b: PlanBlock): string[] {
  switch (b.type) {
    case "p":
    case "h3":
    case "note":
      return [b.text];
    case "list":
      return b.items;
    case "table":
      return b.rows.flat();
    case "chart":
      return b.chart === "market" ? [...visionMarket2026, ...edgeSoftware2026].map((e) => `[[${e.source}]]`) : [];
  }
}

/** Source ids in order of first citation; position + 1 is the printed number. */
export const citedSources: SourceId[] = [];
for (const section of plan)
  for (const block of section.blocks)
    for (const text of texts(block))
      for (const [, id] of text.matchAll(CITE_RE)) {
        getSource(id);
        if (!citedSources.includes(id as SourceId)) citedSources.push(id as SourceId);
      }

export function citationNumber(id: string): number {
  const i = citedSources.indexOf(id as SourceId);
  if (i === -1) throw new Error(`Source not cited in the plan: ${id}`);
  return i + 1;
}
