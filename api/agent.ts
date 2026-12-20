/**
 * POST /api/agent: one model call for the dashboard agent (src/agent).
 *
 * The browser owns the loop: it sends the conversation, gets one assistant turn
 * back as NDJSON (AgentLine, src/agent/protocol.ts), runs any tool calls with
 * the user's own session, and posts again with the results. The system prompt
 * and tool list are set here, never taken from the request.
 *
 * Signed-in users only, rate limited (api/_lib/agent-limits.ts), no credits.
 */
import type { IncomingMessage, ServerResponse } from "node:http";
import { admitAgentStep } from "./_lib/agent-limits.js";
import { AGENT_PROMPT, contextPrompt } from "./_lib/agent-prompt.js";
import { HttpError, handleError, readJson, sendJson } from "./_lib/http.js";
import { requireUser } from "./_lib/session.js";
import {
  ATTACHMENT_NAME_CHARS,
  IMAGE_MEDIA_TYPES,
  MAX_AGENT_BODY_BYTES,
  MAX_ATTACHMENTS,
  MAX_ATTACHMENT_TOTAL_CHARS,
  MAX_HISTORY_CHARS,
  MAX_TEXT_ATTACHMENT_CHARS,
  MAX_MESSAGE_CHARS,
  MAX_TOOL_RESULT_CHARS,
  type AgentAttachment,
  type AgentErrorCode,
  type AgentLine,
  type AgentMessage,
  type AgentRequest,
  type ToolCall,
} from "../src/agent/protocol.js";
import { TOOL_DEFS } from "../src/agent/tool-defs.js";

const MODEL = process.env.OPENROUTER_AGENT_MODEL || "anthropic/claude-haiku-5.5";
const MAX_OUTPUT_TOKENS = 2_000;

const TOOLS = TOOL_DEFS.map(({ name, description, parameters }) => ({ type: "function", function: { name, description, parameters } }));

const refuse = (res: ServerResponse, status: number, code: AgentErrorCode, error: string) => sendJson(res, status, { error, code });

const isText = (v: unknown, max: number): v is string => typeof v === "string" && v.length <= max;

const BASE64 = /^[A-Za-z0-9+/]*={0,2}$/;

/**
 * A user turn's files as model content parts (OpenRouter's OpenAI format):
 * images as `image_url`, PDFs as `file`, text files inlined with their name.
 * A file the browser no longer resends (empty data) becomes a short note.
 */
export function attachmentParts(raw: unknown, budget: { chars: number }): { text: string; parts: Record<string, unknown>[] } {
  const bad = (why: string) => new HttpError(400, `Invalid attachment: ${why}`);
  if (raw === undefined) return { text: "", parts: [] };
  if (!Array.isArray(raw) || raw.length > MAX_ATTACHMENTS) throw bad(`at most ${MAX_ATTACHMENTS} files per message`);
  let text = "";
  const parts: Record<string, unknown>[] = [];
  for (const a of raw as AgentAttachment[]) {
    if (!isText(a?.name, ATTACHMENT_NAME_CHARS) || !isText(a.mediaType, 100) || typeof a.data !== "string") throw bad("malformed file");
    const name = a.name.replace(/[\r\n"<>]/g, " ").trim() || "file";
    budget.chars -= a.data.length;
    if (budget.chars < 0) throw new HttpError(413, "The attached files are too large. Attach fewer or smaller files.");
    if (!a.data) {
      text += `\n\n[${name} was attached earlier in this chat; it is no longer shown to you.]`;
      continue;
    }
    if (a.kind === "text") {
      if (a.data.length > MAX_TEXT_ATTACHMENT_CHARS) throw bad(`${name} is too long`);
      text += `\n\n<attached_file name="${name}">\n${a.data}\n</attached_file>`;
    } else if (a.kind === "image") {
      if (!(IMAGE_MEDIA_TYPES as readonly string[]).includes(a.mediaType) || !BASE64.test(a.data)) throw bad(`${name} is not a PNG, JPEG, WebP or GIF image`);
      parts.push({ type: "image_url", image_url: { url: `data:${a.mediaType};base64,${a.data}` } });
      text += `\n\n[Attached image: ${name}]`;
    } else if (a.kind === "pdf") {
      if (a.mediaType !== "application/pdf" || !BASE64.test(a.data)) throw bad(`${name} is not a PDF`);
      parts.push({ type: "file", file: { filename: name, file_data: `data:application/pdf;base64,${a.data}` } });
      text += `\n\n[Attached PDF: ${name}]`;
    } else throw bad(`${name}: only images, PDFs and text files are supported`);
  }
  return { text, parts };
}

/** History size for MAX_HISTORY_CHARS: attachment data has its own budget. */
export function historyChars(messages: unknown): number {
  return JSON.stringify(messages, (key, value) => (key === "attachments" ? undefined : value)).length;
}

/**
 * Rebuilds the conversation in the model's format from known fields only. A
 * "system" turn, or a tool result nothing asked for, is refused.
 */
export function toModelMessages(messages: unknown): Record<string, unknown>[] {
  const bad = (why: string) => new HttpError(400, `Invalid messages: ${why}`);
  if (!Array.isArray(messages) || messages.length === 0) throw bad("expected a non-empty list");
  if ((messages[0] as AgentMessage)?.role !== "user") throw bad("must start with a user turn");
  const open = new Set<string>();
  const budget = { chars: MAX_ATTACHMENT_TOTAL_CHARS };
  const out = messages.map((raw) => {
    const m = raw as AgentMessage;
    if (m?.role === "tool") {
      if (!open.delete(m.toolCallId)) throw bad("tool result without a call");
      if (!isText(m.content, MAX_TOOL_RESULT_CHARS + 200)) throw bad("tool result too long");
      return { role: "tool", tool_call_id: m.toolCallId, content: m.content };
    }
    if (open.size) throw bad("tool call without a result");
    if (m?.role === "user") {
      const files = attachmentParts(m.attachments, budget);
      const hasFiles = Array.isArray(m.attachments) && m.attachments.length > 0;
      if (!isText(m.content, MAX_MESSAGE_CHARS) || (!m.content.trim() && !hasFiles)) throw bad("user message empty or too long");
      if (!hasFiles) return { role: "user", content: m.content };
      const text = `${m.content.trim() || "(See the attached files.)"}${files.text}`;
      return { role: "user", content: [{ type: "text", text }, ...files.parts] };
    }
    if (m?.role !== "assistant" || typeof m.content !== "string") throw bad("unknown turn");
    const calls = (Array.isArray(m.toolCalls) ? m.toolCalls : []).map((c: ToolCall) => {
      if (typeof c?.id !== "string" || typeof c.name !== "string" || typeof c.arguments !== "string") throw bad("malformed tool call");
      open.add(c.id);
      return { id: c.id, type: "function", function: { name: c.name, arguments: c.arguments } };
    });
    return { role: "assistant", content: m.content || (calls.length ? null : "(no reply)"), ...(calls.length ? { tool_calls: calls } : {}) };
  });
  if (open.size) throw bad("tool call without a result");
  return out;
}

interface Chunk {
  error?: { message?: string };
  choices?: {
    delta?: { content?: string | null; tool_calls?: { index: number; id?: string; function?: { name?: string; arguments?: string } }[] };
    finish_reason?: string | null;
  }[];
}

/** Reads OpenRouter's event stream and emits our lines. */
export async function relay(body: AsyncIterable<Uint8Array>, send: (line: AgentLine) => void): Promise<void> {
  const decoder = new TextDecoder();
  const calls: ToolCall[] = [];
  let buffer = "";
  let finish: string | null = null;

  const onLine = (line: string) => {
    if (!line.startsWith("data:")) return; // comments keep the connection open
    const data = line.slice(5).trim();
    if (!data || data === "[DONE]") return;
    const chunk = JSON.parse(data) as Chunk;
    if (chunk.error) throw new Error(`model stream error: ${chunk.error.message ?? "unknown"}`);
    const choice = chunk.choices?.[0];
    if (choice?.delta?.content) send({ type: "text", delta: choice.delta.content });
    for (const part of choice?.delta?.tool_calls ?? []) {
      const call = (calls[part.index] ??= { id: "", name: "", arguments: "" });
      if (part.id) call.id = part.id;
      if (part.function?.name) call.name = part.function.name;
      if (part.function?.arguments) call.arguments += part.function.arguments;
    }
    if (choice?.finish_reason) finish = choice.finish_reason;
  };

  for await (const bytes of body) {
    buffer += decoder.decode(bytes, { stream: true });
    let nl: number;
    while ((nl = buffer.indexOf("\n")) >= 0) {
      onLine(buffer.slice(0, nl).trim());
      buffer = buffer.slice(nl + 1);
    }
  }
  if (buffer.trim()) onLine(buffer.trim());
  if (!finish) throw new Error("model stream ended early");
  // A call cut off by the length limit has half its arguments: don't run it.
  if (finish === "length") return send({ type: "stop", reason: "length" });
  const complete = calls.filter((c) => c?.id && c.name);
  for (const call of complete) send({ type: "tool_call", call: { ...call, arguments: call.arguments || "{}" } });
  send({ type: "stop", reason: complete.length ? "tools" : "end" });
}

export default async function handler(req: IncomingMessage, res: ServerResponse) {
  try {
    if (req.method !== "POST") throw new HttpError(405, "Method not allowed");
    let user: Awaited<ReturnType<typeof requireUser>>;
    try {
      user = await requireUser(req);
    } catch (err) {
      if (err instanceof HttpError && err.status === 401) return refuse(res, 401, "auth", "Sign in to use the agent.");
      throw err;
    }
    if (!process.env.OPENROUTER_API_KEY) return refuse(res, 503, "unavailable", "The agent isn't set up on this server.");

    const body = await readJson<Partial<AgentRequest>>(req, MAX_AGENT_BODY_BYTES);
    const messages = toModelMessages(body.messages);
    if (historyChars(body.messages) > MAX_HISTORY_CHARS * 2) return refuse(res, 413, "too_long", "This chat is too long. Start a new one.");

    const limited = await admitAgentStep(user.id, MODEL);
    if (limited) return refuse(res, 429, "limit", limited);

    // Stop paying for a reply nobody is reading.
    const upstreamAbort = new AbortController();
    res.on("close", () => upstreamAbort.abort());

    const upstream = await fetch("https://openrouter.ai/api/v1/chat/completions", {
      method: "POST",
      signal: upstreamAbort.signal,
      headers: {
        Authorization: `Bearer ${process.env.OPENROUTER_API_KEY}`,
        "Content-Type": "application/json",
        "HTTP-Referer": "https://openeye.sh",
        "X-Title": "OpenEye",
      },
      body: JSON.stringify({
        model: MODEL,
        stream: true,
        max_tokens: MAX_OUTPUT_TOKENS,
        tools: TOOLS,
        messages: [
          {
            role: "system",
            content: [
              { type: "text", text: AGENT_PROMPT, cache_control: { type: "ephemeral" } },
              { type: "text", text: contextPrompt(body.path, body.timeZone) },
            ],
          },
          ...messages,
        ],
      }),
    });
    if (!upstream.ok || !upstream.body) {
      console.error("[api/agent] model request failed", upstream.status, (await upstream.text().catch(() => "")).slice(0, 500));
      return refuse(res, 503, "unavailable", upstream.status === 429 ? "The agent is busy. Try again in a moment." : "The agent isn't available right now. Try again later.");
    }

    res.statusCode = 200;
    res.setHeader("Content-Type", "application/x-ndjson; charset=utf-8");
    res.setHeader("Cache-Control", "no-store");
    res.setHeader("X-Accel-Buffering", "no");
    const send = (line: AgentLine) => void res.write(`${JSON.stringify(line)}\n`);
    try {
      await relay(upstream.body as unknown as AsyncIterable<Uint8Array>, send);
    } catch (err) {
      if (!upstreamAbort.signal.aborted) {
        console.error("[api/agent]", err);
        send({ type: "error", message: "The reply was interrupted. Try again." });
      }
    }
    res.end();
  } catch (err) {
    if (res.destroyed) return; // the browser left before the model answered
    handleError(res, err, "api/agent");
  }
}
