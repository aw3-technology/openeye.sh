/**
 * Files the user attaches to an agent message: read in the browser, images
 * downscaled, and checked against the limits /api/agent enforces again.
 */
import {
  ATTACHMENT_NAME_CHARS,
  IMAGE_MEDIA_TYPES,
  MAX_ATTACHMENTS,
  MAX_ATTACHMENT_TOTAL_CHARS,
  MAX_TEXT_ATTACHMENT_CHARS,
  type AgentAttachment,
} from "./protocol";

/** What the file input offers. Anything else is refused with a message. */
export const ATTACHMENT_ACCEPT =
  "image/png,image/jpeg,image/webp,image/gif,application/pdf,.pdf,.txt,.md,.markdown,.csv,.tsv,.json,.jsonl,.yaml,.yml,.xml,.html,.css,.log,.ini,.toml,.env.example,.py,.js,.jsx,.ts,.tsx,.sh,.sql,.go,.rs,.java,.c,.h,.cpp,.rb,.php,.swift,.kt";

const TEXT_EXTENSIONS = new Set(ATTACHMENT_ACCEPT.split(",").filter((e) => e.startsWith(".") && e !== ".pdf").map((e) => e.slice(1)));
const TEXT_TYPES = /^(text\/|application\/(json|x-ndjson|xml|yaml|x-yaml|toml|javascript|typescript|x-sh|sql))/;
const MAX_IMAGE_SIDE = 1600;
/** Base64 grows bytes by 4/3: the largest PDF that fits the request. */
export const MAX_PDF_BYTES = Math.floor((MAX_ATTACHMENT_TOTAL_CHARS * 3) / 4);

export interface PendingAttachment extends AgentAttachment {
  id: string;
  /** Bytes as sent (after downscaling). */
  size: number;
  /** data: URL for an image thumbnail. */
  preview?: string;
}

const mb = (bytes: number) => `${(bytes / 1_000_000).toFixed(1)} MB`;

function kindOf(file: File): AgentAttachment["kind"] | null {
  const ext = file.name.split(".").pop()?.toLowerCase() ?? "";
  if (file.type === "application/pdf" || ext === "pdf") return "pdf";
  if (file.type.startsWith("image/")) return "image";
  if (TEXT_TYPES.test(file.type) || TEXT_EXTENSIONS.has(ext)) return "text";
  return null;
}

function toBase64(bytes: ArrayBuffer): string {
  const view = new Uint8Array(bytes);
  let out = "";
  for (let i = 0; i < view.length; i += 0x8000) out += String.fromCharCode(...view.subarray(i, i + 0x8000));
  return btoa(out);
}

async function loadImage(file: File): Promise<HTMLImageElement> {
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.src = url;
    await img.decode();
    return img;
  } finally {
    URL.revokeObjectURL(url);
  }
}

/** Large or unusual images are redrawn at most 1600px on a side, as JPEG. */
async function readImage(file: File): Promise<{ mediaType: string; data: string }> {
  const img = await loadImage(file).catch(() => {
    throw new Error(`${file.name} couldn't be read as an image.`);
  });
  const scale = Math.min(1, MAX_IMAGE_SIDE / Math.max(img.naturalWidth, img.naturalHeight));
  const keep = scale === 1 && file.size <= 1_000_000 && (IMAGE_MEDIA_TYPES as readonly string[]).includes(file.type);
  if (keep) return { mediaType: file.type, data: toBase64(await file.arrayBuffer()) };
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
  canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error(`${file.name} couldn't be resized.`);
  ctx.fillStyle = "#fff"; // JPEG has no transparency
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
  const url = canvas.toDataURL("image/jpeg", 0.85);
  return { mediaType: "image/jpeg", data: url.slice(url.indexOf(",") + 1) };
}

let seq = 0;

/** Reads one file, or throws an Error whose message is shown to the user. */
export async function readAttachment(file: File): Promise<PendingAttachment> {
  const kind = kindOf(file);
  const name = file.name.slice(0, ATTACHMENT_NAME_CHARS) || "file";
  const id = `att-${++seq}`;
  if (!kind) throw new Error(`${name}: only images, PDFs and text files can be attached.`);
  // Empty data means "no longer resent" to /api/agent, which would tell the model it was shown before.
  if (file.size === 0) throw new Error(`${name} is empty.`);
  if (kind === "image") {
    if (file.size > 25_000_000) throw new Error(`${name} is larger than 25 MB.`);
    const { mediaType, data } = await readImage(file);
    return { id, kind, name, mediaType, data, size: Math.floor((data.length * 3) / 4), preview: `data:${mediaType};base64,${data}` };
  }
  if (kind === "pdf") {
    if (file.size > MAX_PDF_BYTES) throw new Error(`${name} is ${mb(file.size)}. PDFs up to ${mb(MAX_PDF_BYTES)} can be attached.`);
    return { id, kind, name, mediaType: "application/pdf", data: toBase64(await file.arrayBuffer()), size: file.size };
  }
  const text = await file.text();
  if (text.includes("\u0000")) throw new Error(`${name} doesn't look like a text file.`);
  if (text.length > MAX_TEXT_ATTACHMENT_CHARS) throw new Error(`${name} is too long. Text files up to ${MAX_TEXT_ATTACHMENT_CHARS.toLocaleString()} characters can be attached.`);
  return { id, kind, name, mediaType: file.type || "text/plain", data: text, size: file.size };
}

/** Adds files to those already waiting, within the per-message limits. */
export async function addAttachments(current: PendingAttachment[], files: File[]): Promise<{ attachments: PendingAttachment[]; error: string | null }> {
  const attachments = [...current];
  const errors: string[] = [];
  for (const file of files) {
    if (attachments.length >= MAX_ATTACHMENTS) {
      errors.push(`Up to ${MAX_ATTACHMENTS} files per message.`);
      break;
    }
    try {
      const next = await readAttachment(file);
      const total = attachments.reduce((n, a) => n + a.data.length, 0) + next.data.length;
      if (total > MAX_ATTACHMENT_TOTAL_CHARS) errors.push(`${next.name} doesn't fit: the files in one message can total about ${mb(MAX_PDF_BYTES)}.`);
      else attachments.push(next);
    } catch (err) {
      errors.push(err instanceof Error ? err.message : String(err));
    }
  }
  return { attachments, error: errors.length ? errors.join(" ") : null };
}

/**
 * Newest files are resent whole; older ones lose their data once the request
 * would pass MAX_ATTACHMENT_TOTAL_CHARS (the model is told they were there).
 */
export function budgetAttachments<M extends { role: string; attachments?: AgentAttachment[] }>(messages: M[]): M[] {
  let left = MAX_ATTACHMENT_TOTAL_CHARS;
  const out = [...messages];
  for (let i = out.length - 1; i >= 0; i--) {
    const m = out[i];
    if (!m.attachments?.length) continue;
    const kept = m.attachments.map((a) => {
      if (a.data.length <= left) {
        left -= a.data.length;
        return a;
      }
      left = 0;
      return { ...a, data: "" };
    });
    out[i] = { ...m, attachments: kept };
  }
  return out;
}
