/**
 * Direct uploads for images over the 4 MB request cap (POST /v1/uploads).
 * The client gets a presigned Vercel Blob PUT URL scoped to one pathname
 * under v1-uploads/<user>/, PUTs the bytes there (no OpenEye key involved),
 * then passes `upload_id` (that pathname) to any image endpoint. Blobs expire
 * after a day (ttlDays).
 *
 * On only with OPENEYE_UPLOADS_ENABLED=true and a Blob token
 * (BLOB_READ_WRITE_TOKEN, or OIDC with BLOB_STORE_ID); otherwise 503.
 * OPENEYE_UPLOADS_ACCESS picks the store's access mode (default "public", like
 * the avatar store; uploads are still unguessable and read server-side only).
 */
import { randomUUID } from "node:crypto";
import { get, issueSignedToken, presignUrl } from "@vercel/blob";
import type { ApiKeyContext } from "./api-key-auth.js";
import { HttpError } from "./http.js";
import { MAX_URL_IMAGE_BYTES } from "./image-input.js";

export const MAX_UPLOAD_BYTES = MAX_URL_IMAGE_BYTES;
const UPLOAD_URL_TTL_MS = 15 * 60 * 1000;
const TYPES: Record<string, string> = { "image/jpeg": "jpg", "image/png": "png" };

export const uploadsEnabled = () =>
  process.env.OPENEYE_UPLOADS_ENABLED === "true" && Boolean(process.env.BLOB_READ_WRITE_TOKEN || process.env.BLOB_STORE_ID);

const access = () => (process.env.OPENEYE_UPLOADS_ACCESS === "private" ? "private" : "public");

/** Blob pathnames can't hold every user id character; keep it path-safe. */
const userPrefix = (userId: string) => `v1-uploads/${userId.replace(/[^A-Za-z0-9_-]/g, "_")}/`;

function assertEnabled() {
  if (!uploadsEnabled()) {
    throw new HttpError(503, "Direct uploads aren't enabled on the hosted API yet. Pass image_url (up to 20 MB) or an image under 4 MB.");
  }
}

/** POST /v1/uploads: a presigned PUT URL for one image. */
export async function createUpload(ctx: ApiKeyContext, body: Record<string, unknown>) {
  assertEnabled();
  const contentType = typeof body.content_type === "string" ? body.content_type.toLowerCase() : "";
  const ext = TYPES[contentType];
  if (!ext) throw new HttpError(400, "content_type must be image/jpeg or image/png");
  if (body.size !== undefined) {
    const size = Number(body.size);
    if (!Number.isInteger(size) || size <= 0) throw new HttpError(400, "size must be a positive integer (bytes)");
    if (size > MAX_UPLOAD_BYTES) throw new HttpError(413, `Uploads must be under ${MAX_UPLOAD_BYTES / 1024 / 1024} MB`);
  }
  const pathname = `${userPrefix(ctx.userId)}${randomUUID()}.${ext}`;
  const validUntil = Date.now() + UPLOAD_URL_TTL_MS;
  const constraints = { allowedContentTypes: [contentType], maximumSizeInBytes: MAX_UPLOAD_BYTES, validUntil };
  const token = await issueSignedToken({ pathname, operations: ["put"], ...constraints });
  const { presignedUrl } = await presignUrl(token, {
    operation: "put",
    pathname,
    access: access(),
    ...constraints,
    addRandomSuffix: false,
    allowOverwrite: false,
    ttlDays: 1,
  });
  return {
    upload_id: pathname,
    upload_url: presignedUrl,
    method: "PUT",
    headers: { "content-type": contentType },
    max_bytes: MAX_UPLOAD_BYTES,
    expires_at: new Date(validUntil).toISOString(),
  };
}

/** The bytes of an upload the calling user made. */
export async function readUpload(ctx: ApiKeyContext, uploadId: unknown): Promise<Buffer> {
  assertEnabled();
  if (typeof uploadId !== "string" || !uploadId.startsWith(userPrefix(ctx.userId)) || uploadId.includes("..")) {
    throw new HttpError(400, "upload_id isn't one of your uploads");
  }
  const blob = await get(uploadId, { access: access() }).catch((err) => {
    console.error("[uploads] get failed", err);
    return null;
  });
  if (!blob || blob.statusCode !== 200 || !blob.stream) {
    throw new HttpError(400, "upload_id not found: PUT the image to upload_url first (uploads expire after a day)");
  }
  if (blob.blob.size > MAX_UPLOAD_BYTES) throw new HttpError(413, `Uploads must be under ${MAX_UPLOAD_BYTES / 1024 / 1024} MB`);
  const chunks: Uint8Array[] = [];
  let size = 0;
  const reader = blob.stream.getReader();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.length;
    if (size > MAX_UPLOAD_BYTES) {
      await reader.cancel();
      throw new HttpError(413, `Uploads must be under ${MAX_UPLOAD_BYTES / 1024 / 1024} MB`);
    }
    chunks.push(value);
  }
  if (size === 0) throw new HttpError(400, "The upload is empty");
  return Buffer.concat(chunks);
}
