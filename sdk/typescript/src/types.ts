/** Wire types of the OpenEye hosted API (https://openeye.sh/v1). Field names match the JSON. */

/** Normalized 0-1, top-left origin. */
export interface BBox {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface ImageSize {
  width: number;
  height: number;
}

export interface Detection {
  label: string;
  confidence: number;
  bbox: BBox;
}

export interface DetectResult {
  model: string;
  objects: Detection[];
  image: ImageSize;
  inference_ms: number;
  credits_used: number;
  /** Set for grounded (open-vocabulary) detection. */
  prompt?: string;
  classes?: string[];
}

export interface DepthStats {
  min: number;
  max: number;
  mean: number;
  median: number;
  p5: number;
  p95: number;
}

export interface DepthResult {
  model: string;
  /** Base64 PNG, 8-bit grayscale, brighter = closer. */
  depth_map: string;
  depth_map_format: "png";
  /** PNG size: input aspect ratio, longest side capped at 1024 px. */
  depth_map_width: number;
  depth_map_height: number;
  encoding: string;
  stats: DepthStats;
  image: ImageSize;
  width: number;
  height: number;
  inference_ms: number;
  credits_used: number;
}

export interface DescribeResult {
  model: string;
  description: string;
  image: ImageSize;
  inference_ms: number;
  credits_used: number;
}

export interface Mask {
  bbox: BBox;
  /** Fraction of the image, 0-1. */
  area: number;
  score: number;
  /** Base64 PNG, 0/255 grayscale, image aspect ratio, longest side capped at 1024 px. */
  mask: string;
}

export interface SegmentResult {
  model: string;
  masks: Mask[];
  image: ImageSize;
  inference_ms: number;
  credits_used: number;
}

export interface OcrLine {
  text: string;
  confidence: number | null;
  bbox: BBox | null;
}

export interface OcrResult {
  model: string;
  text: string;
  lines: OcrLine[];
  image: ImageSize;
  inference_ms: number;
  credits_used: number;
}

export interface Embedding {
  type: "image" | "text";
  /** Position within its type. */
  index: number;
  /** L2-normalized. */
  embedding: number[];
}

export interface EmbedResult {
  model: string;
  dimensions: number;
  embeddings: Embedding[];
  inference_ms: number;
  credits_used: number;
}

export type BatchTask = "detect" | "depth" | "describe" | "segment" | "ocr" | "embed";

export interface BatchResultMap {
  detect: DetectResult;
  depth: DepthResult;
  describe: DescribeResult;
  segment: SegmentResult;
  ocr: OcrResult;
  embed: EmbedResult;
}

export type BatchItemResult<T> =
  | { index: number; ok: true; status: number; result: Omit<T, "credits_used"> }
  | { index: number; ok: false; status: number; error: string };

export interface BatchResult<K extends BatchTask = BatchTask> {
  task: K;
  results: BatchItemResult<BatchResultMap[K]>[];
  succeeded: number;
  failed: number;
  credits_used: number;
  credits_full_price: number;
}

export type ModelTask =
  | "detection"
  | "grounded-detection"
  | "description"
  | "depth"
  | "segmentation"
  | "ocr"
  | "embedding";

export interface Model {
  id: string;
  name: string;
  task: ModelTask;
  endpoint: string;
  credits_per_call: number;
  description: string;
  available: boolean;
  default?: boolean;
  provider?: string;
}

export interface EndpointUsage {
  requests: number;
  credits: number;
  errors?: number;
}

export interface ApiKeyUsage {
  api_key_id: string | null;
  name: string | null;
  key_prefix: string | null;
  requests: number;
  credits: number;
  errors: number;
  by_endpoint: Record<string, EndpointUsage>;
}

export interface Usage {
  balance: number | null;
  credits_remaining: number | null;
  electrum_balance: number | null;
  total_requests: number;
  total_calls: number;
  total_credits_used: number;
  credits_used: number;
  by_endpoint: Record<string, number>;
  daily_credits: Record<string, number>;
  truncated: boolean;
  endpoints: Record<string, EndpointUsage>;
  by_api_key: ApiKeyUsage[];
  current_api_key_id: string | null;
}

export interface Upload {
  upload_id: string;
  upload_url: string;
  method: "PUT";
  headers: Record<string, string>;
  max_bytes: number;
  expires_at: string;
}

export interface Point {
  x: number;
  y: number;
  /** 1 = foreground, 0 = background. */
  label: 0 | 1;
}
