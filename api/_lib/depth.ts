/**
 * Depth Anything V2 (Small) on CPU via onnxruntime-web, the same in-function
 * path as RF-DETR detection (detector.ts). Weights: models/depth-anything-v2-small.onnx
 * or OPENEYE_MODEL_BASE_URL (model-files.ts). Any export taking a
 * [1, 3, 518, 518] ImageNet-normalized tensor and returning relative inverse
 * depth as [1, H, W] or [1, 1, H, W] works (onnx-community and
 * fabio-sim/Depth-Anything-ONNX exports both do).
 */
import * as ort from "onnxruntime-web";
import { PNG } from "pngjs";
import { getOnnxSession, type DecodedImage } from "./detector.js";

export const DEPTH_MODEL_FILE = "depth-anything-v2-small.onnx";
const INPUT_SIZE = 518;
/** Longest side of the returned PNG; full-size maps of big photos would pass Vercel's 4.5 MB response cap. */
export const MAX_MAP_SIDE = 1024;
const MEAN = [0.485, 0.456, 0.406];
const STD = [0.229, 0.224, 0.225];

export interface DepthStats {
  min: number;
  max: number;
  mean: number;
  median: number;
  p5: number;
  p95: number;
}

/** Bilinear sample of channel `c` of an image with `channels` interleaved values per pixel. */
function sample(data: ArrayLike<number>, w: number, h: number, channels: number, c: number, sx: number, sy: number) {
  const x = Math.min(w - 1, Math.max(0, sx));
  const y = Math.min(h - 1, Math.max(0, sy));
  const x0 = Math.floor(x), y0 = Math.floor(y);
  const x1 = Math.min(w - 1, x0 + 1), y1 = Math.min(h - 1, y0 + 1);
  const fx = x - x0, fy = y - y0;
  const p = (xx: number, yy: number) => data[(yy * w + xx) * channels + c];
  const top = p(x0, y0) + (p(x1, y0) - p(x0, y0)) * fx;
  const bottom = p(x0, y1) + (p(x1, y1) - p(x0, y1)) * fx;
  return top + (bottom - top) * fy;
}

/** Squashes the image to 518x518 (as the reference ONNX demos do) into a normalized CHW tensor. */
export function preprocessDepth(img: DecodedImage) {
  const plane = INPUT_SIZE * INPUT_SIZE;
  const tensor = new Float32Array(3 * plane);
  const sx = img.width / INPUT_SIZE, sy = img.height / INPUT_SIZE;
  for (let y = 0; y < INPUT_SIZE; y++) {
    for (let x = 0; x < INPUT_SIZE; x++) {
      for (let c = 0; c < 3; c++) {
        const v = sample(img.data, img.width, img.height, 4, c, (x + 0.5) * sx - 0.5, (y + 0.5) * sy - 0.5) / 255;
        tensor[c * plane + y * INPUT_SIZE + x] = (v - MEAN[c]) / STD[c];
      }
    }
  }
  return tensor;
}

const round = (v: number) => Math.round(v * 10_000) / 10_000;

export function depthStats(values: Float32Array): DepthStats {
  const sorted = Float32Array.from(values).sort();
  const at = (q: number) => sorted[Math.min(sorted.length - 1, Math.max(0, Math.round(q * (sorted.length - 1))))];
  let sum = 0;
  for (const v of sorted) sum += v;
  return {
    min: round(sorted[0]),
    max: round(sorted[sorted.length - 1]),
    mean: round(sum / sorted.length),
    median: round(at(0.5)),
    p5: round(at(0.05)),
    p95: round(at(0.95)),
  };
}

/** Output size: the image's aspect ratio, longest side at most MAX_MAP_SIDE. */
export function mapSize(width: number, height: number) {
  const scale = Math.min(1, MAX_MAP_SIDE / Math.max(width, height));
  return { width: Math.max(1, Math.round(width * scale)), height: Math.max(1, Math.round(height * scale)) };
}

/** Min-max normalizes a [h, w] depth array to an 8-bit grayscale PNG of `out` size (brighter = closer). */
export function encodeDepthPng(depth: Float32Array, w: number, h: number, out: { width: number; height: number }, stats: DepthStats) {
  const range = stats.max - stats.min || 1;
  const png = new PNG({ width: out.width, height: out.height, colorType: 0, inputColorType: 0, inputHasAlpha: false, bitDepth: 8 });
  const gray = Buffer.alloc(out.width * out.height);
  const sx = w / out.width, sy = h / out.height;
  for (let y = 0; y < out.height; y++) {
    for (let x = 0; x < out.width; x++) {
      const v = sample(depth, w, h, 1, 0, (x + 0.5) * sx - 0.5, (y + 0.5) * sy - 0.5);
      gray[y * out.width + x] = Math.max(0, Math.min(255, Math.round(((v - stats.min) / range) * 255)));
    }
  }
  png.data = gray;
  return PNG.sync.write(png, { colorType: 0, inputColorType: 0, inputHasAlpha: false, bitDepth: 8 });
}

export async function estimateDepth(img: DecodedImage, file = DEPTH_MODEL_FILE) {
  const session = await getOnnxSession(file);
  const tensor = preprocessDepth(img);
  const start = performance.now();
  const output = await session.run({
    [session.inputNames[0]]: new ort.Tensor("float32", tensor, [1, 3, INPUT_SIZE, INPUT_SIZE]),
  });
  const inferenceMs = performance.now() - start;
  const out = output[session.outputNames[0]];
  const dims = out.dims as number[];
  const h = dims[dims.length - 2], w = dims[dims.length - 1];
  const depth = out.data as Float32Array;
  const stats = depthStats(depth);
  const size = mapSize(img.width, img.height);
  const png = encodeDepthPng(depth, w, h, size, stats);
  return { png, size, stats, inferenceMs };
}
