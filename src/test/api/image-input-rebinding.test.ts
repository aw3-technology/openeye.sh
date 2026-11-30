// @vitest-environment node
/**
 * DNS rebinding: api/_lib/image-input.ts checks the image_url host before
 * fetching, and the connection's own lookup (publicOnlyLookup) checks again,
 * so a DNS answer that flips to a private address in between is refused.
 */
import { describe, it, expect, vi } from "vitest";
import type { LookupAddress } from "node:dns";

const answers: Record<string, LookupAddress[]> = {
  "public.example": [{ address: "93.184.216.34", family: 4 }],
  "rebind.example": [{ address: "93.184.216.34", family: 4 }, { address: "10.0.0.5", family: 4 }],
};
const lookupCb = vi.fn((host: string, _opts: unknown, cb: (e: Error | null, a: LookupAddress[]) => void) =>
  cb(null, answers[host] ?? []),
);
vi.mock("node:dns", async (orig) => ({ ...(await orig<typeof import("node:dns")>()), lookup: lookupCb }));

const { publicOnlyLookup } = await import("../../../api/_lib/image-input.ts");

function run(host: string, all: boolean) {
  return new Promise<{ err: NodeJS.ErrnoException | null; result: unknown }>((resolve) =>
    publicOnlyLookup(host, { all }, ((err: NodeJS.ErrnoException | null, address: unknown) =>
      resolve({ err, result: address })) as never),
  );
}

describe("publicOnlyLookup", () => {
  it("passes public answers through, in both callback shapes", async () => {
    expect((await run("public.example", false)).result).toBe("93.184.216.34");
    expect((await run("public.example", true)).result).toEqual(answers["public.example"]);
  });

  it("fails when any answer is private", async () => {
    const { err } = await run("rebind.example", true);
    expect(err?.code).toBe("EPRIVATEADDR");
  });

  it("fails on an empty answer", async () => {
    expect((await run("nothing.example", false)).err).toBeTruthy();
  });
});
