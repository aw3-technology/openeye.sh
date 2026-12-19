/**
 * Locates ONNX weights for the models that run inside the Vercel function
 * (RF-DETR detectors, Depth Anything V2 Small). A file bundled at models/<file>
 * (vercel.json includeFiles) wins; otherwise, when OPENEYE_MODEL_BASE_URL is
 * set (e.g. a public Vercel Blob folder), the file is downloaded once per warm
 * instance to /tmp. Without either, the model isn't hosted and callers answer 503.
 */
import { existsSync } from "node:fs";
import { mkdir, rename, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";

/** The largest weights file we'll download into /tmp (Vercel gives 512 MB). */
const MAX_MODEL_BYTES = 300 * 1024 * 1024;
const DOWNLOAD_TIMEOUT_MS = 45_000;

const downloads = new Map<string, Promise<string>>();

export const bundledModelPath = (file: string) => path.join(process.cwd(), "models", file);

const baseUrl = () => process.env.OPENEYE_MODEL_BASE_URL?.replace(/\/+$/, "") || "";

/** Whether `file` can be loaded: bundled, or downloadable from OPENEYE_MODEL_BASE_URL. */
export function modelFileAvailable(file: string) {
  return existsSync(bundledModelPath(file)) || /^https:\/\//.test(baseUrl());
}

/** Absolute path of a local copy of `file`, downloading it first if needed. */
export function resolveModelFile(file: string): Promise<string> {
  const bundled = bundledModelPath(file);
  if (existsSync(bundled)) return Promise.resolve(bundled);
  const base = baseUrl();
  if (!/^https:\/\//.test(base)) return Promise.reject(new Error(`Model file ${file} isn't bundled and OPENEYE_MODEL_BASE_URL is unset`));
  let pending = downloads.get(file);
  if (!pending) {
    pending = download(`${base}/${encodeURIComponent(file)}`, path.join(os.tmpdir(), "openeye-models", file));
    downloads.set(file, pending);
    pending.catch(() => downloads.delete(file));
  }
  return pending;
}

async function download(url: string, dest: string) {
  if (existsSync(dest)) return dest;
  const res = await fetch(url, { signal: AbortSignal.timeout(DOWNLOAD_TIMEOUT_MS) });
  if (!res.ok) throw new Error(`Model download failed (${res.status}) for ${url}`);
  if (Number(res.headers.get("content-length")) > MAX_MODEL_BYTES) throw new Error(`Model file too large: ${url}`);
  const bytes = Buffer.from(await res.arrayBuffer());
  if (bytes.length > MAX_MODEL_BYTES) throw new Error(`Model file too large: ${url}`);
  await mkdir(path.dirname(dest), { recursive: true });
  // Write then rename, so a concurrent cold start never loads a half-written file.
  const tmp = `${dest}.${process.pid}.${Date.now()}.part`;
  await writeFile(tmp, bytes);
  await rename(tmp, dest);
  return dest;
}
