import type { IncomingMessage, ServerResponse } from "node:http";

export class HttpError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/**
 * CORS for the key-authenticated APIs (/v1, /mcp). They read credentials only
 * from the Authorization / X-API-Key headers, never cookies, so any origin may
 * call them (browser MCP clients, Swagger UI "Try it out", web agents) without
 * exposing a session. Returns true when the request was a preflight and has
 * been answered.
 */
export function applyCors(req: IncomingMessage, res: ServerResponse, methods: string): boolean {
  res.setHeader("Access-Control-Allow-Origin", "*");
  res.setHeader("Access-Control-Expose-Headers", "Mcp-Session-Id, Mcp-Protocol-Version, Retry-After, X-RateLimit-Limit, X-RateLimit-Remaining, X-RateLimit-Reset");
  if (req.method !== "OPTIONS") return false;
  res.statusCode = 204;
  res.setHeader("Access-Control-Allow-Methods", `${methods}, OPTIONS`);
  res.setHeader(
    "Access-Control-Allow-Headers",
    (req.headers["access-control-request-headers"] as string | undefined) ??
      "Authorization, Content-Type, X-API-Key, Mcp-Protocol-Version, Mcp-Session-Id, Last-Event-ID",
  );
  res.setHeader("Access-Control-Max-Age", "86400");
  res.end();
  return true;
}

export function sendJson(res: ServerResponse, status: number, data: unknown) {
  res.statusCode = status;
  res.setHeader("Content-Type", "application/json");
  res.setHeader("Cache-Control", "no-store");
  res.end(JSON.stringify(data));
}

export async function readRawBody(req: IncomingMessage, maxBytes: number): Promise<Buffer> {
  const chunks: Buffer[] = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > maxBytes) throw new HttpError(413, "Request body too large");
    chunks.push(chunk as Buffer);
  }
  return Buffer.concat(chunks);
}

export async function readJson<T = Record<string, unknown>>(req: IncomingMessage, maxBytes = 1_000_000): Promise<T> {
  const raw = await readRawBody(req, maxBytes);
  if (raw.length === 0) return {} as T;
  try {
    return JSON.parse(raw.toString("utf8")) as T;
  } catch {
    throw new HttpError(400, "Invalid JSON body");
  }
}

/**
 * vercel.json rewrites `/api/<fn>/<rest>` to `/api/<fn>?__path=<rest>`.
 * Restores `req.url` to the original path so routing (ours and Better Auth's)
 * sees `/api/<fn>/<rest>?<query>`.
 */
export function restoreRewrittenUrl(req: IncomingMessage, prefix: string) {
  const url = new URL(req.url || "/", "http://localhost");
  const rest = url.searchParams.get("__path");
  if (rest === null) return;
  url.searchParams.delete("__path");
  const qs = url.searchParams.toString();
  req.url = `${prefix}/${rest}${qs ? `?${qs}` : ""}`;
}

/** Path segments after the given prefix, e.g. "/api/data/devices/1" → ["devices", "1"]. */
export function pathSegments(req: IncomingMessage, prefix: string): { segments: string[]; query: URLSearchParams } {
  const url = new URL(req.url || "/", "http://localhost");
  const rest = url.pathname.startsWith(prefix) ? url.pathname.slice(prefix.length) : "";
  return {
    segments: rest.split("/").filter(Boolean).map(decodeURIComponent),
    query: url.searchParams,
  };
}

export function handleError(res: ServerResponse, err: unknown, tag: string) {
  if (err instanceof HttpError) return sendJson(res, err.status, { error: err.message });
  // Postgres data (22xxx) and constraint (23xxx) errors are client mistakes.
  const code = (err as { code?: unknown })?.code;
  if (typeof code === "string" && /^2[23]/.test(code)) {
    return sendJson(res, code === "23505" ? 409 : 400, { error: (err as Error).message });
  }
  console.error(`[${tag}]`, err);
  sendJson(res, 500, { error: "Internal server error" });
}
