/**
 * Wire contract between the dashboard agent (src/agent/runtime.ts) and
 * POST /api/agent. Types and constants only, so both sides import it.
 */

/** Why /api/agent refused a step: JSON body `{ error, code }`. */
export const AGENT_ERROR_CODES = ["auth", "limit", "too_long", "unavailable"] as const;
export type AgentErrorCode = (typeof AGENT_ERROR_CODES)[number];

export interface ToolCall {
  id: string;
  name: string;
  /** JSON text, exactly as the model wrote it (replayed unchanged). */
  arguments: string;
}

/** One conversation turn as the browser replays it. The system prompt is the server's. */
export type AgentMessage =
  | { role: "user"; content: string }
  | { role: "assistant"; content: string; toolCalls?: ToolCall[] }
  | { role: "tool"; toolCallId: string; content: string };

export interface AgentRequest {
  messages: AgentMessage[];
  /** Dashboard path the user is looking at, e.g. "/dashboard/fleet". */
  path?: string;
  timeZone?: string;
}

/** One NDJSON line of a reply. A stream without a final `stop` or `error` was cut off. */
export type AgentLine =
  | { type: "text"; delta: string }
  | { type: "tool_call"; call: ToolCall }
  | { type: "stop"; reason: "end" | "tools" | "length" }
  | { type: "error"; message: string };

/** Model calls per user message. */
export const MAX_AGENT_STEPS = 8;
export const MAX_MESSAGE_CHARS = 8_000;
export const MAX_TOOL_RESULT_CHARS = 16_000;
/** The browser drops its oldest turns past this; the server refuses past twice this. */
export const MAX_HISTORY_CHARS = 120_000;
