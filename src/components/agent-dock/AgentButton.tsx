import { useEffect, useRef } from "react";
import { LogoMark } from "@/components/LogoMark";
import { countAwaiting, useAgent } from "@/agent/session";
import { dock, shortcutLabel, useDock } from "./dock-state";

/** The way into the agent: a pill floating over every dashboard page. It makes way for the open panel. */
export function AgentButton() {
  const { open } = useDock();
  const awaiting = useAgent(countAwaiting);
  const ref = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(open);

  // Closing the panel removes the focused control, so hand focus back here.
  useEffect(() => {
    if (wasOpen.current && !open) ref.current?.focus({ preventScroll: true });
    wasOpen.current = open;
  }, [open]);

  if (open) return null;
  return (
    <button
      ref={ref}
      type="button"
      onClick={dock.toggle}
      aria-keyshortcuts="Meta+J Control+J"
      title={`Open the OpenEye agent (${shortcutLabel()})`}
      className="oe-agent-gradient fixed bottom-5 right-5 z-40 flex h-14 items-center gap-3 rounded-full border border-white/15 pl-2 pr-3 text-white shadow-[0_8px_30px_-6px_rgb(0_0_0/0.55)] outline-none transition-[filter,transform] hover:brightness-110 focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background active:scale-[0.98] print:hidden"
    >
      <span className="grid h-10 w-10 place-items-center rounded-full bg-black">
        <LogoMark className="h-5 w-[26px]" />
      </span>
      <span className="text-[15px] font-semibold">Agent</span>
      {awaiting > 0 ? (
        <span className="grid h-7 min-w-7 place-items-center rounded-full bg-white px-2 text-xs font-semibold text-black">
          {awaiting}
          <span className="sr-only"> waiting for approval</span>
        </span>
      ) : (
        <kbd className="hidden h-7 items-center rounded-full bg-white/15 px-2.5 font-sans text-[13px] text-white/85 sm:flex">{shortcutLabel()}</kbd>
      )}
    </button>
  );
}
