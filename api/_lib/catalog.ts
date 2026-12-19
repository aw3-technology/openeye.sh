/**
 * The hosted model catalog (GET /v1/models) and where each model runs:
 * - onnx: inside this function with onnxruntime-web (weights via model-files.ts)
 * - gpu: on the optional GPU host (gpu.ts)
 * - openrouter: a vision-language model through OpenRouter
 * A model is `available` when one of its providers is configured right now.
 */
import { CREDIT_COSTS } from "./credits.js";
import { modelFileAvailable } from "./model-files.js";
import { gpuConfigured } from "./gpu.js";
import { DEPTH_MODEL_FILE } from "./depth.js";

export const VLM_MODEL = process.env.OPENROUTER_VLM_MODEL || "qwen/qwen2.5-vl-72b-instruct";
export const vlmConfigured = () => Boolean(process.env.OPENROUTER_API_KEY);

export type Task = "detection" | "grounded-detection" | "description" | "depth" | "segmentation" | "ocr" | "embedding";

export interface CatalogEntry {
  id: string;
  name: string;
  task: Task;
  endpoint: string;
  credits_per_call: number;
  description: string;
  /** The default model for its endpoint. */
  default?: boolean;
  /** ONNX weights file, for models that can run in this function. */
  file?: string;
  /** Can the GPU host run it? */
  gpu?: boolean;
  /** Can the OpenRouter VLM stand in for it? */
  vlm?: boolean;
}

const yolo = (id: string, name: string, description: string, extra: Partial<CatalogEntry> = {}): CatalogEntry => ({
  id,
  name,
  task: "detection",
  endpoint: "/v1/detect",
  credits_per_call: CREDIT_COSTS.detect,
  description,
  file: `${id === "yolov8" ? "yolov8n" : id}.onnx`,
  gpu: true,
  ...extra,
});

export const CATALOG: CatalogEntry[] = [
  // Listed first and under its old id so existing clients keep finding it.
  yolo("yolov8", "YOLOv8 Nano", "Real-time object detection with 80 COCO classes. Alias of yolov8n."),
  yolo("yolov8n", "YOLOv8 Nano", "Fastest YOLOv8, 80 COCO classes. The default for /v1/detect.", { default: true }),
  yolo("yolov8s", "YOLOv8 Small", "More accurate than nano, about 3x the compute. 80 COCO classes."),
  yolo("yolov8m", "YOLOv8 Medium", "Higher accuracy for small or crowded objects. 80 COCO classes."),
  yolo("yolo11n", "YOLO11 Nano", "Ultralytics YOLO11, nano size. 80 COCO classes."),
  yolo("yolo11s", "YOLO11 Small", "Ultralytics YOLO11, small size. 80 COCO classes."),
  yolo("yolo11m", "YOLO11 Medium", "Ultralytics YOLO11, medium size. 80 COCO classes."),
  {
    id: "owlv2",
    name: "OWLv2",
    task: "grounded-detection",
    endpoint: "/v1/detect",
    credits_per_call: CREDIT_COSTS.detect_grounded,
    description: "Open-vocabulary detection: pass prompt with the things to find, e.g. \"red car, dog\".",
    default: true,
    gpu: true,
  },
  {
    id: "qwen2.5-vl",
    name: "Qwen2.5-VL",
    task: "description",
    endpoint: "/v1/describe",
    credits_per_call: CREDIT_COSTS.describe,
    description: "Scene description and visual Q&A.",
    default: true,
    vlm: true,
  },
  {
    id: "depth-anything-v2",
    name: "Depth Anything V2 Small",
    task: "depth",
    endpoint: "/v1/depth",
    credits_per_call: CREDIT_COSTS.depth,
    description: "Monocular relative depth. Returns a grayscale PNG depth map (brighter = closer) and statistics.",
    default: true,
    file: DEPTH_MODEL_FILE,
    gpu: true,
  },
  {
    id: "sam2",
    name: "SAM 2.1 (hiera tiny)",
    task: "segmentation",
    endpoint: "/v1/segment",
    credits_per_call: CREDIT_COSTS.segment,
    description: "Promptable segmentation from boxes or points, or segment everything. Returns PNG masks.",
    default: true,
    gpu: true,
  },
  {
    id: "rapidocr",
    name: "RapidOCR (PP-OCRv4)",
    task: "ocr",
    endpoint: "/v1/ocr",
    credits_per_call: CREDIT_COSTS.ocr,
    description: "Text recognition with line boxes and confidences.",
    default: true,
    gpu: true,
    vlm: true,
  },
  {
    id: "clip-vit-b-32",
    name: "CLIP ViT-B/32",
    task: "embedding",
    endpoint: "/v1/embed",
    credits_per_call: CREDIT_COSTS.embed,
    description: "512-dimensional image and text embeddings in one space (credits per input).",
    default: true,
    gpu: true,
  },
];

export const findModel = (id: string) => CATALOG.find((m) => m.id === id);
export const modelsFor = (task: Task) => CATALOG.filter((m) => m.task === task);
export const defaultModel = (task: Task) => CATALOG.find((m) => m.task === task && m.default)!;

/** Where `m` runs right now, or null when nothing is configured for it. */
export function providerFor(m: CatalogEntry): "onnx" | "gpu" | "openrouter" | null {
  if (m.file && modelFileAvailable(m.file)) return "onnx";
  if (m.gpu && gpuConfigured()) return "gpu";
  if (m.vlm && vlmConfigured()) return "openrouter";
  return null;
}

export const isAvailable = (m: CatalogEntry) => providerFor(m) !== null;

/** GET /v1/models. */
export function models() {
  return CATALOG.map(({ file: _file, gpu: _gpu, vlm: _vlm, ...m }) => {
    const provider = providerFor({ ...m, file: _file, gpu: _gpu, vlm: _vlm });
    return { ...m, default: m.default ?? false, available: provider !== null, provider };
  });
}
