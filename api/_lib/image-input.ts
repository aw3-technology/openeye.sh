/**
 * Image input shared by the REST API (api/v1.ts) and the remote MCP server
 * (api/mcp.ts): a public http(s) URL or base64 bytes. URL fetches refuse
 * private addresses, including ones a hostname resolves to and every redirect hop.
 */
import { lookup } from "node:dns/promises";
import { isIP } from "node:net";
import { HttpError } from "./http.js";

export const MAX_IMAGE_BYTES = 4 * 1024 * 1024;
const IMAGE_FETCH_TIMEOUT_MS = 10_000;
const MAX_REDIRECTS = 3;

/** Loopback, private, CGNAT, link-local and unique-local literals, plus local-only names. */
export function isPrivateHost(host: string) {
  const h = host.replace(/^\[|\]$/g, "").toLowerCase();
  if (h === "localhost" || h.endsWith(".localhost") || h.endsWith(".internal")) return true;
  if (isIP(h) === 4) return /^(0|10|127|169\.254|192\.168|172\.(1[6-9]|2\d|3[01])|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7]))\./.test(h);
  if (isIP(h) === 6) return h === "::1" || h === "::" || /^(fc|fd|fe80)/.test(h) || h.startsWith("::ffff:");
  return false;
}

/** Throws unless `url` is http(s) and its host, literal or resolved, is public. */
async function assertPublicUrl(url: URL) {
  if (!/^https?:$/.test(url.protocol) || isPrivateHost(url.hostname)) {
    throw new HttpError(400, "image_url must be a public http(s) URL");
  }
  if (isIP(url.hostname.replace(/^\[|\]$/g, ""))) return;
  let addresses: { address: string }[];
  try {
    addresses = await lookup(url.hostname, { all: true });
  } catch {
    throw new HttpError(400, `Couldn't resolve image_url host (${url.host})`);
  }
  if (addresses.some((a) => isPrivateHost(a.address))) {
    throw new HttpError(400, "image_url must be a public http(s) URL");
  }
}

export interface ImageArgs {
  image_url?: unknown;
  image_base64?: unknown;
}

export async function loadImage(args: ImageArgs, fetchImpl: typeof fetch = fetch): Promise<Buffer> {
  const { image_url, image_base64 } = args;
  if (typeof image_base64 === "string" && image_base64) {
    const bytes = Buffer.from(image_base64.replace(/^data:[^,]*,/, ""), "base64");
    if (bytes.length === 0) throw new HttpError(400, "image_base64 is empty or not base64");
    if (bytes.length > MAX_IMAGE_BYTES) throw new HttpError(413, "Image must be under 4 MB");
    return bytes;
  }
  if (typeof image_url !== "string" || !image_url) {
    throw new HttpError(400, "Pass image_url (public http(s) URL) or image_base64. This remote server can't read local files.");
  }
  let url: URL;
  try {
    url = new URL(image_url);
  } catch {
    throw new HttpError(400, "image_url is not a valid URL");
  }

  // Follow redirects by hand so each hop is checked: an open redirect on a
  // public host must not lead the fetch to a private address.
  let res: Response;
  for (let hop = 0; ; hop++) {
    await assertPublicUrl(url);
    try {
      res = await fetchImpl(url, { signal: AbortSignal.timeout(IMAGE_FETCH_TIMEOUT_MS), redirect: "manual" });
    } catch {
      throw new HttpError(400, `Couldn't fetch image_url (${url.host})`);
    }
    const location = res.headers.get("location");
    if (res.status < 300 || res.status >= 400 || !location) break;
    if (hop >= MAX_REDIRECTS) throw new HttpError(400, "image_url redirected too many times");
    try {
      url = new URL(location, url);
    } catch {
      throw new HttpError(400, "image_url redirected to an invalid URL");
    }
  }
  if (!res.ok) throw new HttpError(400, `Fetching image_url returned HTTP ${res.status}`);
  if (Number(res.headers.get("content-length")) > MAX_IMAGE_BYTES) throw new HttpError(413, "Image must be under 4 MB");
  const bytes = Buffer.from(await res.arrayBuffer());
  if (bytes.length > MAX_IMAGE_BYTES) throw new HttpError(413, "Image must be under 4 MB");
  return bytes;
}
