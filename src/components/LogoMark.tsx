/** The three lenses from the OpenEye logo, which has no icon-only file. The third follows the text colour. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 24" className={className} aria-hidden="true">
      <path d="M16 0l7 7-7 7-7-7z" fill="hsl(var(--oe-red))" />
      <path d="M7.5 8.5l7 7-7 7-7-7z" fill="hsl(var(--oe-blue))" />
      <path d="M24.5 8.5l7 7-7 7-7-7z" fill="currentColor" />
    </svg>
  );
}
