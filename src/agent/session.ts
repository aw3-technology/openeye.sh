/**
 * The agent's chat: messages, the running turn and approvals. It lives outside
 * React so a reply keeps going while the user moves between dashboard pages or
 * closes the panel. Kept in memory only, and dropped when the user changes.
 */
import { useSyncExternalStore } from "react";
import {
  MAX_AGENT_STEPS,
  MAX_HISTORY_CHARS,
  MAX_MESSAGE_CHARS,
  MAX_TOOL_RESULT_CHARS,
  type AgentErrorCode,
  type AgentLine,
  type AgentMessage,
  type ToolCall,
} from "./protocol";
import { previewTool, runTool, type Preview, type ToolHost } from "./tools";

export type ToolStatus = "running" | "awaiting" | "done" | "error" | "rejected" | "cancelled";

export interface ToolPart {
  kind: "tool";
  id: string;
  name: string;
  args: Record<string, unknown>;
  status: ToolStatus;
  preview?: Preview;
  error?: string;
}

export type Part = { kind: "text"; text: string } | ToolPart | { kind: "error"; message: string; code?: AgentErrorCode };

export interface ChatMessage {
  id: number;
  role: "user" | "assistant";
  parts: Part[];
}

interface State {
  messages: ChatMessage[];
  running: boolean;
  /** Unsent text, kept while the panel is closed. */
  draft: string;
}

const EMPTY: State = { messages: [], running: false, draft: "" };
let state = EMPTY;
let owner: string | null = null;
let host: ToolHost = { navigate() {}, refreshFleet() {} };
/** What the model is sent. Each finished turn is appended whole. */
let history: AgentMessage[] = [];
let controller: AbortController | null = null;
let nextId = 1;
const approvals = new Map<string, (approved: boolean) => void>();
const listeners = new Set<() => void>();

function set(patch: Partial<State>) {
  state = { ...state, ...patch };
  listeners.forEach((l) => l());
}

/** Oldest turns go first, always cutting at a user message so no tool result loses its call. */
export function trimHistory(messages: AgentMessage[], max = MAX_HISTORY_CHARS): AgentMessage[] {
  let start = 0;
  let size = JSON.stringify(messages).length;
  while (size > max) {
    const next = messages.findIndex((m, i) => i > start && m.role === "user");
    if (next < 0) break;
    size -= JSON.stringify(messages.slice(start, next)).length;
    start = next;
  }
  return messages.slice(start);
}

class AgentError extends Error {
  constructor(message: string, readonly code?: AgentErrorCode) {
    super(message);
  }
}

/** One model call: streams text out and returns the turn. */
async function step(messages: AgentMessage[], signal: AbortSignal, onText: (delta: string) => void) {
  let res: Response;
  try {
    res = await fetch("/api/agent", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      signal,
      body: JSON.stringify({ messages: trimHistory(messages), path: window.location.pathname, timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone }),
    });
  } catch (err) {
    if (signal.aborted) throw err;
    throw new AgentError("Couldn't reach the agent. Check your connection and try again.");
  }
  if (!res.ok || !res.body || !res.headers.get("content-type")?.includes("ndjson")) {
    const body = (await res.json().catch(() => null)) as { error?: string; code?: AgentErrorCode } | null;
    throw new AgentError(body?.error ?? "The agent isn't available here.", body?.code);
  }

  let text = "";
  const calls: ToolCall[] = [];
  let stop: "end" | "tools" | "length" | null = null;
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const line of lines) {
      if (!line) continue;
      const ev = JSON.parse(line) as AgentLine;
      if (ev.type === "text") {
        text += ev.delta;
        onText(ev.delta);
      } else if (ev.type === "tool_call") calls.push(ev.call);
      else if (ev.type === "error") throw new AgentError(ev.message);
      else stop = ev.reason;
    }
    if (done) break;
  }
  if (!stop) throw new AgentError("The reply was cut off. Try again.");
  return { text, calls, stop };
}

const STOPPED = "Stopped by the user before it ran";

function patchReply(id: number, fn: (parts: Part[]) => Part[]) {
  set({ messages: state.messages.map((m) => (m.id === id ? { ...m, parts: fn(m.parts) } : m)) });
}

/** Runs one tool call, asking first when it changes something. Returns what the model is told. */
async function callTool(call: ToolCall, replyId: number, signal: AbortSignal): Promise<string> {
  const patch = (p: Partial<ToolPart>) => patchReply(replyId, (parts) => parts.map((x) => (x.kind === "tool" && x.id === call.id ? { ...x, ...p } : x)));
  let args: Record<string, unknown> = {};
  let failed: string | null = null;
  try {
    const parsed: unknown = JSON.parse(call.arguments || "{}");
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) args = parsed as Record<string, unknown>;
  } catch {
    failed = "The arguments weren't valid JSON";
  }
  patchReply(replyId, (parts) => [...parts, { kind: "tool", id: call.id, name: call.name, args, status: "running" }]);
  try {
    if (failed) throw new Error(failed);
    const preview = await previewTool(call.name, args);
    if (signal.aborted) {
      patch({ status: "cancelled" });
      return JSON.stringify({ error: STOPPED });
    }
    if (preview) {
      patch({ status: "awaiting", preview });
      const approved = await new Promise<boolean>((resolve) => approvals.set(call.id, resolve));
      approvals.delete(call.id);
      if (signal.aborted) {
        patch({ status: "cancelled" });
        return JSON.stringify({ error: STOPPED });
      }
      if (!approved) {
        patch({ status: "rejected" });
        return JSON.stringify({ error: "The user rejected this change" });
      }
      patch({ status: "running" });
    }
    const result = JSON.stringify((await runTool(call.name, args, host)) ?? null);
    patch({ status: "done" });
    return result.length > MAX_TOOL_RESULT_CHARS ? `${result.slice(0, MAX_TOOL_RESULT_CHARS)} [cut: ask for less]` : result;
  } catch (err) {
    const error = err instanceof Error ? err.message : String(err);
    patch({ status: "error", error });
    return JSON.stringify({ error });
  }
}

async function runTurn(text: string) {
  const ctl = new AbortController();
  controller = ctl;
  const reply: ChatMessage = { id: nextId++, role: "assistant", parts: [] };
  set({ running: true, messages: [...state.messages, reply] });

  // Only complete exchanges are kept, so a failed step never leaves the history in a state the server refuses.
  const turn: AgentMessage[] = [{ role: "user", content: text }];
  const onText = (delta: string) => {
    if (ctl.signal.aborted) return;
    patchReply(reply.id, (parts) => {
      const last = parts[parts.length - 1];
      return last?.kind === "text" ? [...parts.slice(0, -1), { kind: "text", text: last.text + delta }] : [...parts, { kind: "text", text: delta }];
    });
  };
  const note = (part: Part) => patchReply(reply.id, (parts) => [...parts, part]);

  try {
    for (let n = 0; ; n++) {
      if (n === MAX_AGENT_STEPS) {
        note({ kind: "error", message: "That took more steps than I can do in one go. Ask me to continue." });
        break;
      }
      const out = await step([...history, ...turn], ctl.signal, onText);
      turn.push({ role: "assistant", content: out.text, ...(out.calls.length ? { toolCalls: out.calls } : {}) });
      if (out.stop === "length") note({ kind: "error", message: "The reply hit its length limit. Ask me to continue." });
      if (!out.calls.length) break;
      for (const call of out.calls) {
        // After Stop, the remaining calls are answered but not run.
        const content = ctl.signal.aborted ? JSON.stringify({ error: STOPPED }) : await callTool(call, reply.id, ctl.signal);
        turn.push({ role: "tool", toolCallId: call.id, content });
      }
      if (ctl.signal.aborted) break;
    }
  } catch (err) {
    if (!ctl.signal.aborted) {
      const known = err instanceof AgentError;
      if (!known) console.error("[agent]", err);
      note({ kind: "error", message: known ? err.message : "Something went wrong. Try again.", code: known ? err.code : undefined });
    }
  }
  // A reset (new chat, another user) took over: leave its state alone.
  if (controller !== ctl) return;
  history = trimHistory([...history, ...turn]);
  controller = null;
  set({ running: false });
}

function abort() {
  controller?.abort();
  approvals.forEach((resolve) => resolve(false));
  approvals.clear();
}

export const agent = {
  get: () => state,
  subscribe(listener: () => void) {
    listeners.add(listener);
    return () => void listeners.delete(listener);
  },
  /** Attach to the signed-in user. Another user's chat is dropped. */
  bind(userId: string, nextHost: ToolHost) {
    host = nextHost;
    if (owner === userId) return;
    agent.reset();
    owner = userId;
  },
  setDraft: (draft: string) => set({ draft: draft.slice(0, MAX_MESSAGE_CHARS) }),
  send(raw: string) {
    const text = raw.trim().slice(0, MAX_MESSAGE_CHARS);
    if (!text || state.running) return;
    set({ draft: "", messages: [...state.messages, { id: nextId++, role: "user", parts: [{ kind: "text", text }] }] });
    void runTurn(text);
  },
  answer: (callId: string, approved: boolean) => approvals.get(callId)?.(approved),
  stop: abort,
  reset() {
    abort();
    controller = null;
    history = [];
    set(EMPTY);
  },
};

export function useAgent<T>(select: (s: State) => T): T {
  return useSyncExternalStore(agent.subscribe, () => select(state), () => select(EMPTY));
}

export const countAwaiting = (s: State) =>
  s.messages.reduce((n, m) => n + m.parts.filter((p) => p.kind === "tool" && p.status === "awaiting").length, 0);
