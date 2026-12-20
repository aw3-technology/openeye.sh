import type { CSSProperties } from "react";
import { cn } from "@/lib/utils";

/** The agent's face: a lens ringed by a turning blue-to-red gradient, which speeds up and glows while it works. */
export function Orb({ active = false, size = 20, className }: { active?: boolean; size?: number; className?: string }) {
  return <span aria-hidden="true" data-active={active} className={cn("oe-orb", className)} style={{ "--oe-orb": `${size}px` } as CSSProperties} />;
}
