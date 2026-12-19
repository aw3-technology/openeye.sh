import { useOpenEyeConnection } from "@/hooks/useOpenEyeConnection";

/**
 * Status of the user's own `openeye serve`, not of their account. On openeye.sh
 * that server is optional, so having none set up is neutral, not an error.
 */
export function ConnectionStatus() {
  const { isConnected, healthData, serverUrl } = useOpenEyeConnection();
  const hasServer = serverUrl.trim() !== "";

  const label = isConnected
    ? `${healthData?.model || "connected"} — ${serverUrl}`
    : hasServer
      ? `can't reach ${serverUrl}`
      : "no local server";
  const dot = isConnected ? "bg-terminal-green" : hasServer ? "bg-destructive" : "bg-muted-foreground/50";

  return (
    <div
      className="flex items-center gap-2 text-xs font-mono text-muted-foreground"
      role="status"
      title={hasServer ? undefined : "Optional. Run `openeye serve` and add its URL under Server on the dashboard. The hosted API works without it."}
    >
      <span className={`h-2 w-2 rounded-full ${dot}`} aria-hidden="true" />
      <span className="sr-only sm:not-sr-only">{label}</span>
    </div>
  );
}
