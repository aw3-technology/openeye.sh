export interface TerminalLine {
  text: string;
  color: "green" | "muted" | "default" | "amber";
}

export interface Command {
  label: string;
  command: string;
  description: string;
}

export interface ValueProp {
  label: string;
  description: string;
}

export const planTerminalLines: TerminalLine[] = [
  { text: '$ openeye agent run --vlm --goal "keep the workspace safe"', color: "green" },
  { text: "", color: "default" },
  { text: "[TICK 1] Perceiving...", color: "muted" },
  { text: "[DETECT] 3 objects: cup_01, book_01, knife_01", color: "green" },
  { text: "[SCENE] workspace clear, 1 hazard flagged", color: "green" },
  { text: "", color: "default" },
  { text: "[TICK 2] Reasoning...", color: "muted" },
  { text: "[VLM] knife_01 near edge — fall risk detected", color: "amber" },
  { text: "[PLAN] Move knife_01 → safe_zone_b", color: "green" },
  { text: "", color: "default" },
  { text: "[TICK 3] Acting...", color: "muted" },
  { text: "[EXEC] Sent action to robot adapter", color: "amber" },
  { text: "[DONE] Hazard resolved. Monitoring resumed.", color: "green" },
];

export const commands: Command[] = [
  { label: "Run", command: "openeye run yolov8 image.jpg", description: "Run inference on any image with any model. Returns unified JSON with objects, depth maps, segmentation masks, or VLA actions." },
  { label: "Watch", command: "openeye watch --safety", description: "Live camera feed with real-time detection, tracking, zone and line counting, rules that fire webhooks or MQTT, and safety zone alerts. Supports multi-model stacking." },
  { label: "Serve", command: "openeye serve yolov8 --port 8000", description: "Start a FastAPI server (127.0.0.1 by default) with REST API, async jobs, WebSocket and RTSP streams, optional API key and gRPC, Prometheus metrics, and a live dashboard." },
  { label: "Agent", command: "openeye agent run --goal 'monitor safety'", description: "Agentic perception loop with observation memory and VLM reasoning. Continuously perceive, reason, and act toward a goal." },
  { label: "Fleet", command: "openeye fleet ls --type robot", description: "Register, monitor, and deploy to edge devices. Supports canary rollouts, OTA updates, and real-time alerts." },
  { label: "MLOps", command: "openeye mlops pipelines", description: "Manage model lifecycle with A/B testing, shadow deployments, feedback loops, and automated retraining pipelines." },
  { label: "Govern", command: "openeye govern audit", description: "Enforce safety policies, review audit trails, and monitor policy violations across your perception fleet." },
  { label: "API", command: "openeye api detect photo.jpg", description: "Client for the hosted inference API at openeye.sh/v1. Detect objects, describe scenes, estimate depth, check credit usage, and list hosted models from the CLI." },
  { label: "Bench", command: "openeye bench yolov8 --runs 20", description: "Benchmark any model's inference speed. Reports mean, median, and p95 latency with FPS on your hardware." },
  { label: "Pull", command: "openeye pull grounding-dino", description: "Download any vision model from the registry, or import your own weights (./best.pt --as name, hf:org/repo:file). Weights land in ~/.openeye/models; missing runtime packages get a one-line install hint." },
];

export const valueProps: ValueProp[] = [
  { label: "Safety-first", description: "Real-time human detection and robot halt" },
  { label: "Model-agnostic", description: "13 registry models (YOLO detect/pose/classify, RF-DETR, DINO, SAM 2, Depth Anything, OCR, faces, CLIP, SmolVLA) plus your own weights and Qwen2.5-VL reasoning" },
  { label: "Self-hosted", description: "Registry models run locally — frames leave your network only if you turn on a cloud VLM" },
  { label: "Open source", description: "MIT — inspect, modify, deploy freely" },
];
