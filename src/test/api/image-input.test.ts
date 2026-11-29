// @vitest-environment node
/**
 * api/_lib/image-input.ts fetches agent-supplied image URLs for /v1 and /mcp.
 * It must refuse private addresses whether they are literal, resolved from a
 * hostname, or reached through a redirect from a public URL.
 */
import { describe, it, expect, vi } from "vitest";

const lookup = vi.fn(async (host: string) =>
  host === "internal.example.com" ? [{ address: "10.0.0.5", family: 4 }] : [{ address: "93.184.216.34", family: 4 }],
);
vi.mock("node:dns/promises", () => ({ lookup, default: { lookup } }));

const { isPrivateHost, loadImage } = await import("../../../api/_lib/image-input.ts");

const image = () => new Response(new Uint8Array([0x89, 0x50, 0x4e, 0x47]), { status: 200 });
const redirect = (to: string) => new Response(null, { status: 302, headers: { location: to } });

describe("image input", () => {
  it("treats loopback, private, CGNAT and link-local literals as private", () => {
    for (const h of ["127.0.0.1", "10.1.2.3", "172.16.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1", "[::1]", "localhost"]) {
      expect(isPrivateHost(h), h).toBe(true);
    }
    expect(isPrivateHost("93.184.216.34")).toBe(false);
    expect(isPrivateHost("100.128.0.1")).toBe(false);
  });

  it("fetches a public URL", async () => {
    const fetchImpl = vi.fn(async () => image());
    const bytes = await loadImage({ image_url: "https://example.com/cat.png" }, fetchImpl as unknown as typeof fetch);
    expect(bytes.length).toBe(4);
  });

  it("refuses a hostname that resolves to a private address", async () => {
    const fetchImpl = vi.fn(async () => image());
    await expect(loadImage({ image_url: "http://internal.example.com/x.png" }, fetchImpl as unknown as typeof fetch)).rejects.toThrow(/public/);
    expect(fetchImpl).not.toHaveBeenCalled();
  });

  it("refuses a redirect from a public URL to a private one", async () => {
    const fetchImpl = vi.fn(async () => redirect("http://169.254.169.254/latest/meta-data"));
    await expect(loadImage({ image_url: "https://example.com/r" }, fetchImpl as unknown as typeof fetch)).rejects.toThrow(/public/);
    expect(fetchImpl).toHaveBeenCalledOnce();
  });

  it("follows a public redirect", async () => {
    const fetchImpl = vi.fn().mockResolvedValueOnce(redirect("/cat.png")).mockResolvedValueOnce(image());
    const bytes = await loadImage({ image_url: "https://example.com/r" }, fetchImpl as unknown as typeof fetch);
    expect(bytes.length).toBe(4);
    expect(String(fetchImpl.mock.calls[1][0])).toBe("https://example.com/cat.png");
  });

  it("stops after too many redirects", async () => {
    const fetchImpl = vi.fn(async () => redirect("https://example.com/again"));
    await expect(loadImage({ image_url: "https://example.com/r" }, fetchImpl as unknown as typeof fetch)).rejects.toThrow(/too many/);
  });
});
