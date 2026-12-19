/**
 * The optional GPU inference host for models too heavy for a Vercel function
 * (OWLv2 grounded detection, SAM 2, OCR, CLIP embeddings, and depth when its
 * ONNX file isn't configured). It is the Python control plane
 * (backend/src/fleet/routers/internal_infer.py) on a GPU machine:
 *
 *   POST ${OPENEYE_GPU_URL}/internal/infer/<task>
 *   Authorization: Bearer ${OPENEYE_GPU_TOKEN}   (the host's OPENEYE_INTERNAL_TOKEN)
 *   { "image_base64"?: "...", "options": { ... } }
 *   -> 200 with the endpoint's result JSON (no credits_used), or {"detail": "..."} with 4xx/5xx
 *
 * No billing happens there: this function charges and logs, then calls the host.
 * Until both variables are set the tasks that need it answer 503.
 */
import { HttpError } from "./http.js";

export type GpuTask = "detect" | "grounded_detect" | "depth" | "segment" | "ocr" | "embed";

const TIMEOUT_MS = 50_000;

export const gpuConfigured = () => Boolean(process.env.OPENEYE_GPU_URL && process.env.OPENEYE_GPU_TOKEN);

export async function gpuInfer<T = Record<string, unknown>>(task: GpuTask, image: Buffer | null, options: Record<string, unknown>): Promise<T> {
  if (!gpuConfigured()) throw new HttpError(503, "This model isn't hosted yet");
  const base = process.env.OPENEYE_GPU_URL!.replace(/\/+$/, "");
  let res: Response;
  try {
    res = await fetch(`${base}/internal/infer/${task}`, {
      method: "POST",
      headers: { Authorization: `Bearer ${process.env.OPENEYE_GPU_TOKEN}`, "Content-Type": "application/json" },
      body: JSON.stringify({ ...(image ? { image_base64: image.toString("base64") } : {}), options }),
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch (err) {
    console.error(`[gpu] ${task} request failed`, err);
    throw new HttpError(502, "The inference host didn't answer");
  }
  const body = (await res.json().catch(() => null)) as Record<string, unknown> | null;
  if (res.ok && body) return body as T;
  const detail = typeof body?.detail === "string" ? body.detail : typeof body?.error === "string" ? body.error : "";
  // Validation errors and "model unavailable" pass through; anything else is the host's fault.
  if (res.status === 400 || res.status === 413 || res.status === 415 || res.status === 503) {
    throw new HttpError(res.status, detail || `Inference failed (${res.status})`);
  }
  console.error(`[gpu] ${task} answered ${res.status}`, detail);
  throw new HttpError(502, `Inference host error (${res.status})`);
}
