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

/**
 * A file the user attached to a message. Images and PDFs are base64 (no
 * `data:` prefix); text files are their UTF-8 text. `data` is "" once the
 * browser stops resending an older file (see MAX_ATTACHMENT_TOTAL_CHARS):
 * the model is then told the file was there but is no longer shown.
 */
export interface AgentAttachment {
  kind: AttachmentKind;
  name: string;
  mediaType: string;
  data: string;
}
export type AttachmentKind = "image" | "pdf" | "text";

/** One conversation turn as the browser replays it. The system prompt is the server's. */
export type AgentMessage =
  | { role: "user"; content: string; attachments?: AgentAttachment[] }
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

/** Files per message. */
export const MAX_ATTACHMENTS = 5;
/** All attachment `data` in one request: keeps the body under Vercel's 4.5 MB function limit. */
export const MAX_ATTACHMENT_TOTAL_CHARS = 3_400_000;
/** One text file, in characters. */
export const MAX_TEXT_ATTACHMENT_CHARS = 100_000;
/** The request body the server accepts (attachments plus history). */
export const MAX_AGENT_BODY_BYTES = 4_400_000;
export const IMAGE_MEDIA_TYPES = ["image/png", "image/jpeg", "image/webp", "image/gif"] as const;
export const ATTACHMENT_NAME_CHARS = 200;
