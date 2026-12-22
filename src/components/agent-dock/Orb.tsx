import { LogoMark } from "@/components/LogoMark";
import { cn } from "@/lib/utils";

/** The agent's face: the three lenses from the OpenEye logo, the same mark as the Agent button. They pulse while it works. */
export function Orb({ active = false, size = 20, className }: { active?: boolean; size?: number; className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={cn("inline-grid flex-none place-items-center", active && "animate-pulse motion-reduce:animate-none", className)}
      style={{ width: size, height: size }}
    >
      <LogoMark className="h-[75%] w-full" />
    </span>
  );
}
