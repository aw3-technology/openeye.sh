import { Ban, Check, CircleAlert, Hand, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { agent, type ToolPart, type ToolStatus } from "@/agent/session";
import { toolDef } from "@/agent/tool-defs";

const ICON: Record<ToolStatus, JSX.Element> = {
  running: <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-foreground" />,
  awaiting: <Hand className="h-3.5 w-3.5 text-primary" />,
  done: <Check className="h-3.5 w-3.5 text-oe-green" />,
  error: <CircleAlert className="h-3.5 w-3.5 text-destructive" />,
  rejected: <Ban className="h-3.5 w-3.5 text-muted-foreground" />,
  cancelled: <Ban className="h-3.5 w-3.5 text-muted-foreground" />,
};

const NOTE: Partial<Record<ToolStatus, string>> = { running: "Working", rejected: "Rejected", cancelled: "Stopped" };

/** One tool call: a single line for lookups, an approval card for changes. */
export function ToolCard({ part }: { part: ToolPart }) {
  const title = toolDef(part.name)?.title ?? part.name;
  const query = part.name === "search_docs" && typeof part.args.query === "string" ? part.args.query : null;

  if (!part.preview) {
    return (
      <div className="flex w-fit max-w-full items-start gap-2 rounded-lg border bg-card/60 px-2.5 py-1.5 text-xs text-muted-foreground">
        <span className="mt-px shrink-0">{ICON[part.status]}</span>
        <span className="min-w-0 break-words">
          {title}
          {query ? `: ${query}` : ""}
          {part.error ? <span className="text-destructive"> · {part.error}</span> : null}
          {NOTE[part.status] ? <span className="sr-only"> ({NOTE[part.status]})</span> : null}
        </span>
      </div>
    );
  }

  const awaiting = part.status === "awaiting";
  return (
    <div className={`rounded-xl border bg-card p-3 text-sm transition-[border-color,box-shadow] duration-300 ${awaiting ? "border-primary/60 shadow-[0_0_0_3px_hsl(var(--primary)/0.1),0_8px_30px_-12px_hsl(var(--oe-red)/0.5)]" : ""}`} role={awaiting ? "group" : undefined} aria-label={awaiting ? "Approval needed" : undefined}>
      <div className="flex items-start gap-2">
        <span className="mt-0.5 shrink-0">{ICON[part.status]}</span>
        <div className="min-w-0 flex-1 break-words">
          <p className="font-medium">{part.preview.summary}</p>
          {part.preview.details?.map((d, i) => (
            <p key={i} className="mt-0.5 text-xs text-muted-foreground">{d}</p>
          ))}
          {part.error ? <p className="mt-1 text-xs text-destructive">{part.error}</p> : null}
        </div>
        {NOTE[part.status] || part.status === "done" ? <span className="shrink-0 text-xs text-muted-foreground">{NOTE[part.status] ?? "Done"}</span> : null}
      </div>
      {awaiting ? (
        <div className="mt-3 flex gap-2">
          <Button size="sm" className="h-8" onClick={() => agent.answer(part.id, true)}>Approve</Button>
          <Button size="sm" variant="outline" className="h-8" onClick={() => agent.answer(part.id, false)}>Reject</Button>
        </div>
      ) : null}
    </div>
  );
}
