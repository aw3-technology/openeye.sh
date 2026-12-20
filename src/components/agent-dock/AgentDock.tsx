/**
 * The signed-in agent's right sidebar, modelled on Audya's AgentDock. It is the
 * last child of the dashboard's row: on wide screens it pushes the page, on
 * narrow ones and in full screen it covers it. Opened from the
 * floating button or ⌘J / Ctrl+J.
 */
import { useEffect, useRef, useState, type PointerEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { agent } from "@/agent/session";
import { useAuth } from "@/hooks/useAuth";
import { AgentPanel } from "./AgentPanel";
import { clampWidth, dock, NARROW_QUERY, useDock, useMedia, WIDTH_MAX, WIDTH_MIN, WIDTH_NORMAL } from "./dock-state";

export function AgentDock() {
  const { user, isDemo } = useAuth();
  const { open, fullscreen, width } = useDock();
  const narrow = useMedia(NARROW_QUERY);
  const [dragWidth, setDragWidth] = useState<number | null>(null);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const userId = user?.id;

  useEffect(() => {
    if (!userId) return;
    agent.bind(userId, {
      navigate,
      refreshFleet: () => void qc.invalidateQueries({ queryKey: ["fleet"] }),
    });
  }, [userId, navigate, qc]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.metaKey || e.ctrlKey) || e.shiftKey || e.altKey || e.key.toLowerCase() !== "j") return;
      e.preventDefault();
      dock.toggle();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const panel = <AgentPanel signedIn={!!user && !isDemo} />;

  if (narrow || fullscreen) {
    return (
      <DialogPrimitive.Root open={open} onOpenChange={(next) => !next && (narrow ? dock.close() : dock.set({ fullscreen: false }))}>
        <DialogPrimitive.Portal>
          <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-black/60" />
          <DialogPrimitive.Content
            aria-describedby={undefined}
            className={`fixed z-50 overflow-hidden border-foreground/10 bg-background outline-none ${narrow ? "inset-y-0 right-0 w-full border-l sm:w-[420px]" : "inset-6 rounded-outer border"}`}
          >
            <DialogPrimitive.Title className="sr-only">OpenEye agent</DialogPrimitive.Title>
            {panel}
          </DialogPrimitive.Content>
        </DialogPrimitive.Portal>
      </DialogPrimitive.Root>
    );
  }

  if (!open) return null;
  return (
    <aside aria-label="OpenEye agent" className="sticky top-0 h-svh shrink-0 border-l border-foreground/[0.07] duration-200 animate-in fade-in slide-in-from-right-6 motion-reduce:animate-none" style={{ width: dragWidth ?? width }}>
      <ResizeHandle width={width} onDrag={setDragWidth} />
      {panel}
    </aside>
  );
}

function ResizeHandle({ width, onDrag }: { width: number; onDrag: (w: number | null) => void }) {
  const start = useRef<{ x: number; width: number } | null>(null);
  const at = (e: PointerEvent) => clampWidth(start.current!.width + start.current!.x - e.clientX);
  const end = (e: PointerEvent) => {
    if (!start.current) return;
    dock.set({ width: at(e) });
    start.current = null;
    onDrag(null);
  };
  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label="Resize agent panel"
      aria-valuenow={width}
      aria-valuemin={WIDTH_MIN}
      aria-valuemax={WIDTH_MAX}
      tabIndex={0}
      onPointerDown={(e) => {
        e.preventDefault(); // no text selection while dragging
        e.currentTarget.setPointerCapture(e.pointerId);
        start.current = { x: e.clientX, width };
      }}
      onPointerMove={(e) => start.current && onDrag(at(e))}
      onPointerUp={end}
      onPointerCancel={end}
      onDoubleClick={() => dock.set({ width: WIDTH_NORMAL })}
      onKeyDown={(e) => {
        if (e.key === "ArrowLeft") dock.set({ width: clampWidth(width + 24) });
        if (e.key === "ArrowRight") dock.set({ width: clampWidth(width - 24) });
      }}
      className="absolute inset-y-0 -left-1 z-40 w-2 cursor-col-resize touch-none outline-none transition-colors hover:bg-primary/30 focus-visible:bg-primary/60"
    />
  );
}
