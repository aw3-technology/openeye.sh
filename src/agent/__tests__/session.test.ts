/**
 * The agent's turn loop: changes wait for approval, rejected and stopped ones
 * never run, and one user's chat never reaches another.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { AgentLine, AgentMessage } from "../protocol";
import { TOOL_DEFS } from "../tool-defs";

const fleet = vi.hoisted(() => ({
  getDevice: vi.fn(async (id: string) => ({ id, name: "Dock cam", status: "online", tags: {} })),
  listDevices: vi.fn(async () => []),
  restartDevice: vi.fn(async () => ({ status: "restart_queued" })),
}));
vi.mock("@/lib/fleet-client", () => fleet);

const { agent, countAwaiting, trimHistory } = await import("../session");
const { toolNames } = await import("../tools");
const { searchDocs, readDoc } = await import("../docs-index");

const host = { navigate: vi.fn(), refreshFleet: vi.fn() };
const requests: AgentMessage[][] = [];
function replies(...turns: AgentLine[][]) {
  vi.stubGlobal("fetch", vi.fn(async (_url: string, init: RequestInit) => {
    requests.push(JSON.parse(String(init.body)).messages);
    const lines = turns.shift() ?? [{ type: "stop", reason: "end" }];
    return new Response(lines.map((l) => `${JSON.stringify(l)}\n`).join(""), { headers: { "content-type": "application/x-ndjson" } });
  }));
}
const tool = (name: string, args: object, id = "c1"): AgentLine[] => [{ type: "tool_call", call: { id, name, arguments: JSON.stringify(args) } }, { type: "stop", reason: "tools" }];
const say = (text: string): AgentLine[] => [{ type: "text", delta: text }, { type: "stop", reason: "end" }];
const idle = () => vi.waitFor(() => expect(agent.get().running).toBe(false));
const awaiting = () => vi.waitFor(() => expect(countAwaiting(agent.get())).toBe(1));
const lastParts = () => agent.get().messages.at(-1)!.parts;
const toolResult = () => requests.at(-1)!.find((m) => m.role === "tool")!.content;

let n = 0;
beforeEach(() => {
  vi.clearAllMocks();
  requests.length = 0;
  agent.bind(`user-${++n}`, host);
});

it("has an implementation for every tool the model is offered, and no extras", () => {
  expect(toolNames().sort()).toEqual(TOOL_DEFS.map((t) => t.name).sort());
});

describe("a turn", () => {
  it("runs lookups straight away and sends the result back", async () => {
    replies(tool("list_devices", {}), say("No devices yet."));
    agent.send("any devices?");
    await idle();
    expect(toolResult()).toContain('"total":0');
    expect(lastParts().map((p) => p.kind)).toEqual(["tool", "text"]);
  });

  it("waits for approval before a change, and names the real device", async () => {
    replies(tool("restart_device", { device_id: "d1" }), say("Restarting."));
    agent.send("restart it");
    await awaiting();
    expect(lastParts()[0]).toMatchObject({ preview: { summary: "Restart Dock cam" } });
    expect(fleet.restartDevice).not.toHaveBeenCalled();
    agent.answer("c1", true);
    await idle();
    expect(fleet.restartDevice).toHaveBeenCalledExactlyOnceWith("d1");
    expect(host.refreshFleet).toHaveBeenCalled();
  });

  it("doesn't run a rejected change and tells the model", async () => {
    replies(tool("restart_device", { device_id: "d1" }), say("OK."));
    agent.send("restart it");
    await awaiting();
    agent.answer("c1", false);
    await idle();
    expect(fleet.restartDevice).not.toHaveBeenCalled();
    expect(toolResult()).toContain("rejected");
  });

  it("doesn't run a change that was waiting when the user pressed Stop, and the chat still works", async () => {
    replies(tool("restart_device", { device_id: "d1" }), say("Hello."));
    agent.send("restart it");
    await awaiting();
    agent.stop();
    await idle();
    expect(fleet.restartDevice).not.toHaveBeenCalled();
    expect(lastParts()[0]).toMatchObject({ status: "cancelled" });
    agent.send("hi");
    await idle();
    expect(toolResult()).toContain("Stopped");
  });

  it("opens dashboard pages only", async () => {
    replies([...tool("open_page", { path: "https://evil.example" }, "a").slice(0, 1), ...tool("open_page", { path: "/dashboard/fleet" }, "b")], say("Done."));
    agent.send("go");
    await idle();
    expect(host.navigate.mock.calls).toEqual([["/dashboard/fleet"]]);
  });

  it("refuses ids that would change the request path, and unknown tools", async () => {
    replies([...tool("restart_device", { device_id: "../api_keys/1" }, "a").slice(0, 1), ...tool("constructor", {}, "b")], say("Sorry."));
    agent.send("go");
    await idle();
    expect(fleet.getDevice).not.toHaveBeenCalled();
    expect(lastParts().slice(0, 2)).toMatchObject([{ status: "error" }, { status: "error" }]);
  });

  it("stops after the step limit", async () => {
    replies(...Array.from({ length: 20 }, (_, i) => tool("list_devices", {}, `c${i}`)));
    agent.send("loop");
    await idle();
    expect(requests).toHaveLength(8);
    expect(lastParts().at(-1)).toMatchObject({ kind: "error" });
  });

  it("shows the server's reason when it refuses", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Response.json({ error: "You've reached today's limit for the agent.", code: "limit" }, { status: 429 })));
    agent.send("hi");
    await idle();
    expect(lastParts()).toEqual([{ kind: "error", message: "You've reached today's limit for the agent.", code: "limit" }]);
  });
});

it("drops the chat and any waiting change when another user signs in", async () => {
  replies(tool("restart_device", { device_id: "d1" }), say("x"));
  agent.send("restart it");
  await awaiting();
  agent.bind("someone-else", host);
  expect(agent.get().messages).toEqual([]);
  await new Promise((r) => setTimeout(r, 20));
  expect(fleet.restartDevice).not.toHaveBeenCalled();
  replies(say("Hi."));
  agent.send("hello");
  await idle();
  expect(requests.at(-1)).toEqual([{ role: "user", content: "hello" }]);
});

it("trims old turns at a user message", () => {
  const turn = (i: number): AgentMessage[] => [
    { role: "user", content: `q${i}` },
    { role: "assistant", content: "", toolCalls: [{ id: `${i}`, name: "t", arguments: "{}" }] },
    { role: "tool", toolCallId: `${i}`, content: "x".repeat(500) },
  ];
  const out = trimHistory([...turn(1), ...turn(2), ...turn(3)], 1_500);
  expect(out[0]).toEqual({ role: "user", content: "q2" });
  expect(trimHistory(turn(1), 10)).toHaveLength(3);
});

it("finds docs pages", () => {
  expect(searchDocs("detect API python")[0].id).toMatch(/hosted-detect|sdk-python/);
  expect(searchDocs("rate limits")[0].id).toBe("rate-limits");
  expect(searchDocs("zzzz")).toEqual([]);
  expect(readDoc("hosted-detect")?.url).toBe("/docs/hosted-detect");
  expect(readDoc("../secrets")).toBeNull();
});
