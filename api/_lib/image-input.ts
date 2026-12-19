/**
 * Image input shared by the REST API (api/v1.ts) and the remote MCP server
 * (api/mcp.ts): a public http(s) URL or base64 bytes. URL fetches refuse
 * private addresses, including ones a hostname resolves to and every redirect hop.
 * The address is checked again in the connection's own DNS lookup
 * (`publicOnlyLookup`), so a DNS answer that changes between the check and the
 * connection (DNS rebinding) can't reach a private address either.
 */
import { lookup } from "node:dns/promises";
import { lookup as lookupCallback, type LookupAddress } from "node:dns";
import { request as httpRequest, type IncomingMessage } from "node:http";
import { request as httpsRequest } from "node:https";
import { isIP, type LookupFunction } from "node:net";
import { HttpError } from "./http.js";

/** Inline images (multipart, base64, raw body) ride in the request, which Vercel caps at 4.5 MB. */
export const MAX_IMAGE_BYTES = 4 * 1024 * 1024;
/** Images fetched from image_url (or an upload) don't count against the request cap. */
export const MAX_URL_IMAGE_BYTES = 20 * 1024 * 1024;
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

const PRIVATE_ADDRESS = "EPRIVATEADDR";

/** DNS lookup for outgoing image fetches that fails on any private address. */
export const publicOnlyLookup: LookupFunction = (hostname, options, callback) => {
  lookupCallback(hostname, { ...options, all: true }, (err, addresses) => {
    const list = (addresses ?? []) as LookupAddress[];
    if (err) return callback(err, "", 0);
    if (!list.length || list.some((a) => isPrivateHost(a.address))) {
      return callback(Object.assign(new Error(`${hostname} resolves to a private address`), { code: PRIVATE_ADDRESS }), "", 0);
    }
    if (options.all) return (callback as unknown as (e: null, a: LookupAddress[]) => void)(null, list);
    callback(null, list[0].address, list[0].family);
  });
};

/**
 * Minimal GET with `publicOnlyLookup`, returning a fetch Response (no
 * redirects followed; loadImage checks each hop). Reads at most `limit` bytes.
 */
export function pinnedFetch(url: URL, opts: { signal?: AbortSignal; limit?: number } = {}): Promise<Response> {
  const limit = opts.limit ?? MAX_URL_IMAGE_BYTES;
  const send = url.protocol === "https:" ? httpsRequest : httpRequest;
  return new Promise((resolve, reject) => {
    const req = send(url, { method: "GET", lookup: publicOnlyLookup, signal: opts.signal, headers: { "user-agent": "OpenEye image fetch (+https://openeye.sh)" } }, (res: IncomingMessage) => {
      const chunks: Buffer[] = [];
      let size = 0;
      res.on("data", (chunk: Buffer) => {
        size += chunk.length;
        if (size > limit) {
          req.destroy();
          reject(new HttpError(413, `Image must be under ${limit / 1024 / 1024} MB`));
          return;
        }
        chunks.push(chunk);
      });
      res.on("end", () => {
        const headers = new Headers();
        for (const [k, v] of Object.entries(res.headers)) {
          if (v !== undefined) headers.set(k, Array.isArray(v) ? v.join(", ") : v);
        }
        const status = res.statusCode ?? 502;
        const nullBody = [101, 204, 205, 304].includes(status);
        resolve(new Response(nullBody ? null : Buffer.concat(chunks), { status: status < 200 ? 502 : status, headers }));
      });
      res.on("error", reject);
    });
    req.on("error", reject);
    req.end();
  });
}

export interface ImageArgs {
  image_url?: unknown;
  image_base64?: unknown;
}

/** Content types an image_url may answer with (S3-style stores often send octet-stream). */
const ACCEPTED_URL_TYPES = /^(image\/[\w.+-]+|application\/octet-stream|binary\/octet-stream)$/;

type FetchLike = (url: URL, init: { signal: AbortSignal; redirect: "manual" }) => Promise<Response>;

export async function loadImage(args: ImageArgs, fetchImpl: FetchLike = (url, init) => pinnedFetch(url, init)): Promise<Buffer> {
  const { image_url, image_base64 } = args;
  if (typeof image_base64 === "string" && image_base64) {
    const bytes = Buffer.from(image_base64.replace(/^data:[^,]*,/, ""), "base64");
    if (bytes.length === 0) throw new HttpError(400, "image_base64 is empty or not base64");
    if (bytes.length > MAX_IMAGE_BYTES) throw new HttpError(413, "Image must be under 4 MB");
    return bytes;
  }
  if (typeof image_url !== "string" || !image_url) {
    throw new HttpError(400, "Pass image_url (public http(s) URL), image_base64 or upload_id. This remote server can't read local files.");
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
    } catch (err) {
      if (err instanceof HttpError) throw err;
      if ((err as { code?: unknown })?.code === PRIVATE_ADDRESS) {
        throw new HttpError(400, "image_url must be a public http(s) URL");
      }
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
  const type = (res.headers.get("content-type") ?? "").split(";")[0].trim().toLowerCase();
  if (type && !ACCEPTED_URL_TYPES.test(type)) {
    throw new HttpError(415, `image_url must point to an image (it answered Content-Type: ${type.slice(0, 100)})`);
  }
  const tooBig = () => new HttpError(413, `Images from image_url must be under ${MAX_URL_IMAGE_BYTES / 1024 / 1024} MB`);
  if (Number(res.headers.get("content-length")) > MAX_URL_IMAGE_BYTES) throw tooBig();
  const bytes = Buffer.from(await res.arrayBuffer());
  if (bytes.length > MAX_URL_IMAGE_BYTES) throw tooBig();
  if (bytes.length === 0) throw new HttpError(400, "image_url returned an empty body");
  return bytes;
}
