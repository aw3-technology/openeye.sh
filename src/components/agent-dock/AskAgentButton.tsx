import { Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { countAwaiting, useAgent } from "@/agent/session";
import { dock, shortcutLabel, useDock } from "./dock-state";

/** The way into the agent: labelled, always in the dashboard header. */
export function AskAgentButton() {
  const { open } = useDock();
  const awaiting = useAgent(countAwaiting);
  return (
    <Button
      size="sm"
      onClick={dock.toggle}
      aria-expanded={open}
      aria-keyshortcuts="Meta+J Control+J"
      title={`${open ? "Close" : "Open"} the OpenEye agent (${shortcutLabel()})`}
      className="h-8 shrink-0 gap-1.5 rounded-full px-3"
    >
      <Sparkles className="h-4 w-4" aria-hidden="true" />
      <span>
        Ask<span className="hidden sm:inline"> OpenEye</span>
      </span>
      {awaiting > 0 && !open ? (
        <span className="grid h-5 min-w-5 place-items-center rounded-full bg-primary-foreground px-1 text-xs font-semibold text-primary">
          {awaiting}
          <span className="sr-only"> waiting for approval</span>
        </span>
      ) : (
        <kbd className="hidden font-sans text-xs opacity-70 lg:inline">{shortcutLabel()}</kbd>
      )}
    </Button>
  );
}
