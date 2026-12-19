/**
 * RF-DETR Nano (Roboflow, Apache 2.0) object detection on CPU via
 * onnxruntime-web (WebAssembly), so it runs inside a Vercel function without
 * native binaries or PyTorch. See models/README.md for where the weights come from.
 * Output matches backend/src/fleet/services/inference_service.py `detect`.
 */
import path from "node:path";
import * as ort from "onnxruntime-web";
import jpeg from "jpeg-js";
import { PNG } from "pngjs";
import { HttpError } from "./http.js";

const INPUT_SIZE = 384;
const MAX_DETECTIONS = 300;
// ImageNet statistics, which RF-DETR's backbone was trained with.
const MEAN = [0.485, 0.456, 0.406];
const STD = [0.229, 0.224, 0.225];
// Decoding is pure JS; very large photos would be slow and memory-hungry.
const MAX_PIXELS = 25_000_000;

/** Indexed by COCO category id, which is what RF-DETR predicts. The gaps are ids COCO never used. */
const COCO_CLASSES: (string | null)[] = [
  null, "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat", "traffic light",
  "fire hydrant", null, "stop sign", "parking meter", "bench", "bird", "cat", "dog", "horse", "sheep", "cow",
  "elephant", "bear", "zebra", "giraffe", null, "backpack", "umbrella", null, null, "handbag", "tie",
  "suitcase", "frisbee", "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove",
  "skateboard", "surfboard", "tennis racket", "bottle", null, "wine glass", "cup", "fork", "knife", "spoon",
  "bowl", "banana", "apple", "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake",
  "chair", "couch", "potted plant", "bed", null, "dining table", null, null, "toilet", null, "tv", "laptop",
  "mouse", "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink", "refrigerator", null,
  "book", "clock", "vase", "scissors", "teddy bear", "hair drier", "toothbrush",
];

export interface DecodedImage {
  width: number;
  height: number;
  /** RGBA, 4 bytes per pixel. */
  data: Uint8Array;
}

export interface Detection {
  label: string;
  confidence: number;
  bbox: { x: number; y: number; w: number; h: number };
}

/** Decodes JPEG or PNG bytes (detected by signature) to RGBA. */
export function decodeImage(bytes: Buffer): DecodedImage {
  const isPng = bytes.length > 8 && bytes.readUInt32BE(0) === 0x89504e47;
  const isJpeg = bytes.length > 3 && bytes[0] === 0xff && bytes[1] === 0xd8;
  try {
    if (isPng) {
      const png = PNG.sync.read(bytes);
      if (png.width * png.height > MAX_PIXELS) throw new HttpError(413, "Image is too large (max 25 megapixels)");
      return { width: png.width, height: png.height, data: png.data };
    }
    if (isJpeg) {
      const img = jpeg.decode(bytes, {
        useTArray: true,
        formatAsRGBA: true,
        maxResolutionInMP: MAX_PIXELS / 1_000_000,
        maxMemoryUsageInMB: 512,
      });
      return { width: img.width, height: img.height, data: img.data };
    }
  } catch (err) {
    if (err instanceof HttpError) throw err;
    throw new HttpError(400, "Could not decode the image");
  }
  throw new HttpError(415, "Image must be JPEG or PNG");
}

let sessionPromise: Promise<ort.InferenceSession> | null = null;

function getSession() {
  if (!sessionPromise) {
    ort.env.wasm.numThreads = 1;
    ort.env.wasm.wasmPaths = path.join(process.cwd(), "node_modules/onnxruntime-web/dist/");
    sessionPromise = ort.InferenceSession.create(path.join(process.cwd(), "models/rfdetr-nano.onnx"), {
      executionProviders: ["wasm"],
    });
    sessionPromise.catch(() => {
      sessionPromise = null;
    });
  }
  return sessionPromise;
}

/** Stretches the image to a 384x384 CHW float tensor (RF-DETR doesn't letterbox) and normalizes it. */
function preprocess(img: DecodedImage) {
  const plane = INPUT_SIZE * INPUT_SIZE;
  const tensor = new Float32Array(3 * plane);
  const scaleX = img.width / INPUT_SIZE;
  const scaleY = img.height / INPUT_SIZE;

  for (let y = 0; y < INPUT_SIZE; y++) {
    const sy = Math.max(0, Math.min(img.height - 1, (y + 0.5) * scaleY - 0.5));
    const y0 = Math.floor(sy);
    const y1 = Math.min(img.height - 1, y0 + 1);
    const fy = sy - y0;
    for (let x = 0; x < INPUT_SIZE; x++) {
      const sx = Math.max(0, Math.min(img.width - 1, (x + 0.5) * scaleX - 0.5));
      const x0 = Math.floor(sx);
      const x1 = Math.min(img.width - 1, x0 + 1);
      const fx = sx - x0;
      for (let c = 0; c < 3; c++) {
        const p00 = img.data[(y0 * img.width + x0) * 4 + c];
        const p01 = img.data[(y0 * img.width + x1) * 4 + c];
        const p10 = img.data[(y1 * img.width + x0) * 4 + c];
        const p11 = img.data[(y1 * img.width + x1) * 4 + c];
        const top = p00 + (p01 - p00) * fx;
        const bottom = p10 + (p11 - p10) * fx;
        tensor[c * plane + y * INPUT_SIZE + x] = ((top + (bottom - top) * fy) / 255 - MEAN[c]) / STD[c];
      }
    }
  }
  return tensor;
}

const round4 = (v: number) => Math.round(v * 10_000) / 10_000;
const clamp01 = (v: number) => Math.min(1, Math.max(0, v));

export async function detect(img: DecodedImage, confidence: number): Promise<{ objects: Detection[]; inferenceMs: number }> {
  const session = await getSession();
  const tensor = preprocess(img);
  const start = performance.now();
  const output = await session.run({
    [session.inputNames[0]]: new ort.Tensor("float32", tensor, [1, 3, INPUT_SIZE, INPUT_SIZE]),
  });
  const inferenceMs = performance.now() - start;

  // dets: [1, queries, 4] as cx, cy, w, h in 0-1. labels: [1, queries, 91] logits.
  const dets = output.dets.data as Float32Array;
  const logits = output.labels.data as Float32Array;
  const [, queries, classCount] = output.labels.dims as number[];

  const objects: Detection[] = [];
  for (let i = 0; i < queries; i++) {
    // One label per query: its best class. RF-DETR is trained to give one query per object, so no NMS.
    let best = -Infinity;
    let cls = 0;
    for (let c = 0; c < classCount; c++) {
      if (COCO_CLASSES[c] && logits[i * classCount + c] > best) {
        best = logits[i * classCount + c];
        cls = c;
      }
    }
    const score = 1 / (1 + Math.exp(-best));
    if (score < confidence) continue;
    const [cx, cy, w, h] = dets.subarray(i * 4, i * 4 + 4);
    const x0 = clamp01(cx - w / 2);
    const y0 = clamp01(cy - h / 2);
    objects.push({
      label: COCO_CLASSES[cls]!,
      confidence: round4(score),
      bbox: { x: round4(x0), y: round4(y0), w: round4(clamp01(cx + w / 2) - x0), h: round4(clamp01(cy + h / 2) - y0) },
    });
  }
  objects.sort((a, b) => b.confidence - a.confidence);
  return { objects: objects.slice(0, MAX_DETECTIONS), inferenceMs };
}
