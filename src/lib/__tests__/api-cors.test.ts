/**
 * Regression: /mcp answered CORS preflights with 405, so browser MCP clients
 * (MCP Inspector, web agents) could not connect. applyCors (api/_lib/http.ts)
 * now answers preflights for /mcp and /v1.
 */
import { describe, expect, it } from "vitest";
import type { IncomingMessage, ServerResponse } from "node:http";
import { applyCors } from "../../../api/_lib/http";

function fakeRes() {
  const headers: Record<string, string> = {};
  const res = {
    statusCode: 200,
    ended: false,
    setHeader(k: string, v: string) {
      headers[k.toLowerCase()] = v;
    },
    end() {
      res.ended = true;
    },
  };
  return { res, headers };
}

const req = (method: string, headers: Record<string, string> = {}) => ({ method, headers }) as unknown as IncomingMessage;

describe("applyCors", () => {
  it("answers a preflight with 204 and the requested headers", () => {
    const { res, headers } = fakeRes();
    const handled = applyCors(
      req("OPTIONS", { "access-control-request-headers": "authorization, content-type, mcp-protocol-version" }),
      res as unknown as ServerResponse,
      "POST",
    );
    expect(handled).toBe(true);
    expect(res.statusCode).toBe(204);
    expect(res.ended).toBe(true);
    expect(headers["access-control-allow-origin"]).toBe("*");
    expect(headers["access-control-allow-methods"]).toBe("POST, OPTIONS");
    expect(headers["access-control-allow-headers"]).toContain("mcp-protocol-version");
    // Credentials are header-only; never allow cookies cross-origin.
    expect(headers["access-control-allow-credentials"]).toBeUndefined();
  });

  it("adds the origin header and lets other methods through", () => {
    const { res, headers } = fakeRes();
    expect(applyCors(req("POST"), res as unknown as ServerResponse, "POST")).toBe(false);
    expect(res.ended).toBe(false);
    expect(headers["access-control-allow-origin"]).toBe("*");
    expect(headers["access-control-expose-headers"]).toContain("Mcp-Session-Id");
  });
});
