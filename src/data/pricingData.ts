export interface PricingFeature {
  text: string;
  included: boolean;
}

export interface PricingPlanTier {
  name: string;
  price: string;
  description: string;
  cta: string;
  ctaHref: string;
  highlighted?: boolean;
  badge?: string;
  features: PricingFeature[];
}

export interface FaqItem {
  question: string;
  answer: string;
}

export interface CompetitorFeature {
  label: string;
  openeye: string | boolean;
  competitors: Record<string, string | boolean>;
}

export const pricingTiers: PricingPlanTier[] = [
  {
    name: "Open Source",
    price: "Free forever",
    description:
      "Self-hosted CLI with the full perception stack. Run on your own hardware, no strings attached.",
    cta: "Get Started",
    ctaHref: "/docs/installation",
    highlighted: true,
    badge: "Available Now",
    features: [
      { text: "Full CLI toolchain (run, serve, watch, bench)", included: true },
      { text: "13 registry models (YOLO detect/pose/classify, RF-DETR, DINO, SAM 2, Grounded SAM 2, Depth, OCR, faces, CLIP, SmolVLA), your own weights, + Qwen2.5-VL reasoning", included: true },
      { text: "Dual-layer perception (YOLO + VLM reasoning)", included: true },
      { text: "REST, WebSocket & gRPC API server, plus a local MCP server for agents", included: true },
      { text: "Real-time dashboard with 19+ pages", included: true },
      { text: "Scene graph generation & spatial reasoning", included: true },
      { text: "MLOps pipeline (registry, A/B testing, shadow deploys)", included: true },
      { text: "Fleet management CLI", included: true },
      { text: "Safety governance framework", included: true },
      { text: "GPU acceleration (CUDA + Apple MPS)", included: true },
      { text: "MIT license", included: true },
      { text: "Community support (GitHub)", included: true },
    ],
  },
  {
    name: "Cloud",
    price: "Pay per call",
    description:
      "Hosted inference API at openeye.sh/v1. No GPUs to run; buy credits and call it with an API key.",
    cta: "Get an API key",
    ctaHref: "/dashboard/settings/api-keys",
    features: [
      { text: "Everything in Open Source", included: true },
      { text: "Object detection API (YOLO, choose the model size), 1 credit per call", included: true },
      { text: "Open-vocabulary detection from a text prompt, 3 credits per call", included: true },
      { text: "API keys, credits and usage reporting", included: true },
      { text: "Per-key rate limits", included: true },
      { text: "Email support", included: true },
      { text: "Scene description API (Qwen2.5-VL), 3 credits per call", included: true },
      { text: "Depth (2), OCR (2), segmentation (4) and embeddings (1 per input) credits per call", included: true },
      { text: "Batch calls at 20% off, idempotent retries, uploads up to 20 MB", included: true },
      { text: "WebSocket streaming (self-hosted only)", included: false },
      { text: "Custom model deployment", included: false },
    ],
  },
  {
    name: "Enterprise",
    price: "Contact Us",
    description:
      "Managed deployment with custom models, dedicated infrastructure, and fleet-scale ops.",
    cta: "Contact Sales",
    ctaHref: "mailto:sales@openeye.sh",
    features: [
      { text: "Everything in Cloud", included: true },
      { text: "Custom model training & fine-tuning", included: true },
      { text: "Dedicated GPU infrastructure", included: true },
      { text: "Fleet management at scale (1000+ devices)", included: true },
      { text: "On-premise / air-gapped deployment", included: true },
      { text: "OTA updates & maintenance scheduling", included: true },
      { text: "SSO / SAML integration", included: true },
      { text: "Priority support & onboarding", included: true },
      { text: "Custom SLAs & contracts", included: true },
    ],
  },
];

export const competitorNames = [
  "AWS Panorama",
  "Google Vision AI",
  "Azure CV",
  "Viam",
] as const;

export const competitorFeatures: CompetitorFeature[] = [
  {
    label: "Open source",
    openeye: true,
    competitors: {
      "AWS Panorama": false,
      "Google Vision AI": false,
      "Azure CV": false,
      "Viam": true,
    },
  },
  {
    label: "Self-hosted / on-prem",
    openeye: true,
    competitors: {
      "AWS Panorama": "Partial",
      "Google Vision AI": false,
      "Azure CV": "Partial",
      "Viam": true,
    },
  },
  {
    label: "Real-time detection (30+ FPS)",
    openeye: true,
    competitors: {
      "AWS Panorama": true,
      "Google Vision AI": false,
      "Azure CV": false,
      "Viam": true,
    },
  },
  {
    label: "VLM reasoning layer",
    openeye: true,
    competitors: {
      "AWS Panorama": false,
      "Google Vision AI": "Partial",
      "Azure CV": "Partial",
      "Viam": false,
    },
  },
  {
    label: "Scene graph generation",
    openeye: true,
    competitors: {
      "AWS Panorama": false,
      "Google Vision AI": false,
      "Azure CV": false,
      "Viam": false,
    },
  },
  {
    label: "Agentic perception loop",
    openeye: true,
    competitors: {
      "AWS Panorama": false,
      "Google Vision AI": false,
      "Azure CV": false,
      "Viam": false,
    },
  },
  {
    label: "Fleet management",
    openeye: true,
    competitors: {
      "AWS Panorama": true,
      "Google Vision AI": false,
      "Azure CV": "Partial",
      "Viam": true,
    },
  },
  {
    label: "MLOps pipeline (A/B, shadow deploy)",
    openeye: true,
    competitors: {
      "AWS Panorama": "Partial",
      "Google Vision AI": true,
      "Azure CV": true,
      "Viam": false,
    },
  },
  {
    label: "Robot integration (SDK / ROS)",
    openeye: true,
    competitors: {
      "AWS Panorama": false,
      "Google Vision AI": false,
      "Azure CV": false,
      "Viam": true,
    },
  },
  {
    label: "Safety governance & audit",
    openeye: true,
    competitors: {
      "AWS Panorama": false,
      "Google Vision AI": false,
      "Azure CV": false,
      "Viam": false,
    },
  },
  {
    label: "Custom model adapters",
    openeye: true,
    competitors: {
      "AWS Panorama": true,
      "Google Vision AI": true,
      "Azure CV": true,
      "Viam": "Partial",
    },
  },
  {
    label: "No vendor lock-in",
    openeye: true,
    competitors: {
      "AWS Panorama": false,
      "Google Vision AI": false,
      "Azure CV": false,
      "Viam": "Partial",
    },
  },
  {
    label: "Pricing",
    openeye: "$0 self-hosted",
    competitors: {
      "AWS Panorama": "$$$",
      "Google Vision AI": "Pay-per-call",
      "Azure CV": "Pay-per-call",
      "Viam": "Free + paid",
    },
  },
];

export const pricingFaq: FaqItem[] = [
  {
    question: "Is OpenEye really free to use?",
    answer:
      "Yes. The CLI, all model adapters, the dashboard, MLOps pipeline, fleet management, and the local API server are open source under the MIT license. You can self-host everything on your own hardware at no cost.",
  },
  {
    question: "Is the hosted Cloud tier available?",
    answer:
      "Yes. The hosted API at https://openeye.sh/v1 serves YOLOv8 object detection today at 1 credit per call. Create an API key in the dashboard, buy credits, and send images to POST /v1/detect. POST /v1/describe adds Qwen2.5-VL scene description at 3 credits per call. Depth (2 credits), OCR (2), segmentation (4), embeddings (1 per input) and prompt-based open-vocabulary detection (3) run on the same API as each model comes online: GET /v1/models shows which are available, and an unavailable one answers 503 without charging. POST /v1/batch runs up to 32 images at 20% off. Streaming is self-hosted only.",
  },
  {
    question: "What models are supported?",
    answer:
      "The registry has 13 models you can pull: YOLOv8, YOLO26 (plus YOLO26 Pose and YOLO26 Classify), RF-DETR, Grounding DINO, Grounded SAM 2, Depth Anything V2, SAM 2, RapidOCR, YuNet Face, CLIP ViT-B/32 and SmolVLA. VLM reasoning uses Qwen2.5-VL via Nebius Token Factory or OpenRouter, or a local model through Ollama, llama.cpp or MLX. ONNX, TensorRT and Core ML runtimes are available as install extras. Bring your own weights with openeye pull ./best.pt --as mymodel, or add custom models through the adapter system.",
  },
  {
    question: "Do you offer GPU support for self-hosted deployments?",
    answer:
      "Yes. The CLI automatically detects CUDA and MPS (Apple Silicon) and uses GPU acceleration when available; --device (or OPENEYE_DEVICE) picks one explicitly. CPU inference is supported on all platforms as a fallback.",
  },
  {
    question: "How does the dual-layer perception work?",
    answer:
      "Every frame passes through a fast YOLO detection layer (30+ FPS) for real-time geometry. A slower VLM reasoning layer runs in parallel to catch semantic hazards that geometry alone misses, like context-dependent risks. Both layers feed into a unified scene graph.",
  },
  {
    question: "What kind of support is available?",
    answer:
      "Open Source users get community support via GitHub issues and discussions. Cloud users receive email support. Enterprise customers get priority support, dedicated onboarding, and custom SLAs.",
  },
];
