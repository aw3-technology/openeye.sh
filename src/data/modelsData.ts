export interface Model {
  name: string;
  creator: string;
  role: string;
  description: string;
  status: "integrated" | "planned";
  performance?: string;
  provider?: string;
}

export interface ModelGroup {
  category: string;
  color: string;
  heading: string;
  models: Model[];
}

export const modelGroups: ModelGroup[] = [
  {
    category: "Real-Time Detection",
    color: "text-terminal-green",
    heading: "Fast-layer detection models.",
    models: [
      {
        name: "YOLOv8",
        creator: "Ultralytics",
        role: "Primary fast-layer detector",
        description:
          "Real-time object detection with 80 COCO classes. Powers the safety-critical fast detection layer. Supports ONNX and TensorRT backends.",
        status: "integrated",
        performance: "Real-time / ONNX + TRT",
      },
      {
        name: "YOLO26",
        creator: "Ultralytics",
        role: "Next-gen fast-layer detector",
        description:
          "Latest generation YOLO (yolo26n weights from Ultralytics), NMS-free and optimized for speed. Higher accuracy than YOLOv8n at similar latency. Pose and classification variants ship as yolo26-pose and yolo26-cls.",
        status: "integrated",
        performance: "Real-time / 6 MB weights",
      },
      {
        name: "RF-DETR",
        creator: "Roboflow",
        role: "Transformer-based detector",
        description:
          "Real-time detection transformer without NMS post-processing. End-to-end architecture for high-accuracy detection.",
        status: "integrated",
        performance: "Real-time / no NMS",
      },
      {
        name: "YOLOWorld",
        creator: "Tencent AILab",
        role: "Open-vocabulary detector",
        description:
          "Detect any object from a text prompt without retraining. Useful for custom workspace monitoring.",
        status: "planned",
      },
    ],
  },
  {
    category: "Segmentation",
    color: "text-blue-400",
    heading: "Pixel-perfect object boundaries.",
    models: [
      {
        name: "SAM 2",
        creator: "Meta AI",
        role: "Zero-shot segmentation",
        description:
          "Segment Anything Model 2 for precise object boundaries. Automatic mask generation for any object in any image. Used in scene graph construction and spatial reasoning.",
        status: "integrated",
        performance: "Zero-shot / any object",
      },
      {
        name: "Grounded SAM 2",
        creator: "IDEA Research / Meta AI",
        role: "Text-prompted segmentation",
        description:
          "Grounding DINO finds what a text prompt names, then SAM 2.1 turns each box into a mask. Run it as grounded-sam2, or chain models yourself with openeye run grounding-dino+sam2.",
        status: "integrated",
        performance: "Open-vocabulary / masks",
      },
      {
        name: "FastSAM",
        creator: "CASIA-IVA",
        role: "Lightweight segmentation",
        description:
          "CNN-based SAM alternative running significantly faster. Ideal for edge devices and real-time segmentation needs.",
        status: "planned",
      },
    ],
  },
  {
    category: "Vision-Language Models",
    color: "text-terminal-amber",
    heading: "Smart-layer reasoning.",
    models: [
      {
        name: "Qwen2.5-VL",
        creator: "Alibaba Qwen",
        role: "VLM for reasoning",
        description:
          "Multimodal vision-language model for contextual scene understanding and hazard reasoning. Available via Nebius Token Factory and OpenRouter, locally through Ollama (qwen2.5vl), and on the hosted API as POST /v1/describe.",
        status: "integrated",
        provider: "Nebius / OpenRouter / Ollama",
      },
      {
        name: "InternVL 2.5",
        creator: "Shanghai AI Lab",
        role: "Alternative VLM",
        description:
          "Open-source multimodal model with strong visual reasoning. Drop-in replacement via model adapter.",
        status: "planned",
      },
      {
        name: "Phi-3 Vision",
        creator: "Microsoft",
        role: "Edge VLM",
        description:
          "Compact multimodal model optimized for on-device inference. For local-only deployments without cloud access.",
        status: "planned",
      },
    ],
  },
  {
    category: "Detection Frameworks",
    color: "text-terminal-green",
    heading: "Open-vocabulary grounding.",
    models: [
      {
        name: "Grounding DINO",
        creator: "IDEA Research",
        role: "Open-set grounding",
        description:
          "Language-guided object detection for identifying objects by description. Powers natural language scene queries.",
        status: "integrated",
        performance: "Open-vocabulary / text-prompted",
      },
      {
        name: "OWLv2",
        creator: "Google Research",
        role: "Open-world detection",
        description:
          "Scaled open-world detection with self-training. Serves open-vocabulary detection on the hosted API (POST /v1/detect with a prompt) when GET /v1/models lists it available; not yet a local model.",
        status: "planned",
      },
    ],
  },
  {
    category: "Pose, OCR & Embeddings",
    color: "text-blue-400",
    heading: "People, text, faces and search.",
    models: [
      {
        name: "YOLO26 Pose",
        creator: "Ultralytics",
        role: "Human pose estimation",
        description: "Person boxes plus 17 COCO keypoints per person, from the same fast YOLO26 backbone.",
        status: "integrated",
        performance: "Real-time / 17 keypoints",
      },
      {
        name: "YOLO26 Classify",
        creator: "Ultralytics",
        role: "Image classification",
        description: "Top-5 labels from the 1000 ImageNet classes for a whole image.",
        status: "integrated",
        performance: "Real-time / ImageNet-1k",
      },
      {
        name: "RapidOCR",
        creator: "RapidAI",
        role: "Text recognition",
        description: "PP-OCR text detection and recognition on ONNX Runtime. Returns each line of text with its box and confidence.",
        status: "integrated",
        performance: "CPU / ONNX Runtime",
      },
      {
        name: "YuNet Face",
        creator: "OpenCV",
        role: "Face detection",
        description: "Lightweight face detector with five landmarks per face and optional blurring, also used by the governance redaction policy.",
        status: "integrated",
        performance: "CPU / 0.3 MB weights",
      },
      {
        name: "CLIP ViT-B/32",
        creator: "OpenAI / LAION",
        role: "Image and text embeddings",
        description: "Embeds images and text in one 512-dimensional space for similarity search and zero-shot labels from a text prompt.",
        status: "integrated",
        performance: "512-d / zero-shot",
      },
    ],
  },
  {
    category: "Depth & 3D",
    color: "text-muted-foreground",
    heading: "Spatial understanding.",
    models: [
      {
        name: "Depth Anything V2",
        creator: "HKU / TikTok",
        role: "Monocular depth estimation",
        description:
          "Estimate depth from a single camera. Enables spatial reasoning and 3D scene understanding without stereo cameras.",
        status: "integrated",
        performance: "Real-time / single camera",
      },
      {
        name: "DUSt3R",
        creator: "Naver Labs",
        role: "3D reconstruction",
        description:
          "Dense 3D reconstruction from image pairs. For full environment mapping.",
        status: "planned",
      },
    ],
  },
  {
    category: "Vision-Language-Action",
    color: "text-purple-400",
    heading: "From perception to action.",
    models: [
      {
        name: "SmolVLA",
        creator: "HuggingFace",
        role: "Robotic action generation",
        description:
          "Vision-language-action model that outputs robotic control vectors from visual observations. For autonomous manipulation tasks.",
        status: "integrated",
        performance: "Action vectors / CUDA + CPU",
      },
    ],
  },
];

export interface ProductionModel {
  name: string;
  role: string;
  stat: string;
}

export const productionModels: ProductionModel[] = [
  { name: "YOLOv8", role: "Fast detection", stat: "Integrated" },
  { name: "YOLO26", role: "Next-gen detection", stat: "Integrated" },
  { name: "RF-DETR", role: "Transformer detection", stat: "Integrated" },
  { name: "Grounding DINO", role: "Open-set grounding", stat: "Integrated" },
  { name: "Depth Anything V2", role: "Depth estimation", stat: "Integrated" },
  { name: "SAM 2", role: "Segmentation", stat: "Integrated" },
  { name: "SmolVLA", role: "Vision-language-action", stat: "Integrated" },
  { name: "Qwen2.5-VL", role: "VLM reasoning", stat: "Integrated" },
  { name: "Grounded SAM 2", role: "Text-prompted segmentation", stat: "Integrated" },
  { name: "YOLO26 Pose", role: "Pose estimation", stat: "Integrated" },
  { name: "RapidOCR", role: "OCR", stat: "Integrated" },
  { name: "CLIP ViT-B/32", role: "Embeddings", stat: "Integrated" },
];

export interface BenchmarkRow {
  model: string;
  task: string;
  speed: string;
  accuracy: string;
  size: string;
  backend: string;
}

export const benchmarks: BenchmarkRow[] = [
  {
    model: "YOLO26n",
    task: "Detection",
    speed: "~1.7 ms",
    accuracy: "40.9 mAP",
    size: "6 MB",
    backend: "ONNX / TRT",
  },
  {
    model: "YOLOv8n",
    task: "Detection",
    speed: "~1.5 ms",
    accuracy: "37.3 mAP",
    size: "6 MB",
    backend: "ONNX / TRT",
  },
  {
    model: "RF-DETR",
    task: "Detection",
    speed: "~6 ms",
    accuracy: "54.0 mAP",
    size: "120 MB",
    backend: "PyTorch",
  },
  {
    model: "Grounding DINO",
    task: "Grounding",
    speed: "~40 ms",
    accuracy: "Open-vocab",
    size: "341 MB",
    backend: "PyTorch",
  },
  {
    model: "SAM 2",
    task: "Segmentation",
    speed: "~50 ms",
    accuracy: "Zero-shot",
    size: "150 MB",
    backend: "PyTorch",
  },
  {
    model: "Depth Anything V2",
    task: "Depth",
    speed: "~15 ms",
    accuracy: "SOTA monocular",
    size: "98 MB",
    backend: "PyTorch",
  },
  {
    model: "SmolVLA",
    task: "VLA",
    speed: "~80 ms",
    accuracy: "Action vectors",
    size: "500 MB",
    backend: "CUDA / CPU",
  },
  {
    model: "Qwen2.5-VL",
    task: "VLM",
    speed: "~2 s",
    accuracy: "Contextual",
    size: "Cloud API",
    backend: "Nebius",
  },
];

export interface AdapterStep {
  step: string;
  title: string;
  description: string;
}

export const adapterSteps: AdapterStep[] = [
  {
    step: "01",
    title: "Register",
    description:
      "Every model implements a common ModelAdapter interface — pull, load, and predict. Adding a new model means writing one file.",
  },
  {
    step: "02",
    title: "Resolve",
    description:
      "At runtime the adapter registry resolves a model name to the correct adapter. Weights are pulled from the model hub or local cache.",
  },
  {
    step: "03",
    title: "Run",
    description:
      "The pipeline calls adapter.predict() on every frame. Detection, segmentation, depth, and VLM adapters all share the same contract.",
  },
  {
    step: "04",
    title: "Swap",
    description:
      "Switch models by changing the model name you pass to openeye run, serve, or watch. Every adapter returns the same JSON, so no application code changes.",
  },
];

export interface ModelFaq {
  question: string;
  answer: string;
}

export const modelFaqs: ModelFaq[] = [
  {
    question: "How do I add a custom model?",
    answer:
      "Write a Python file with an Adapter class that implements the ModelAdapter interface (pull, load, and predict) and register it with openeye register-adapter <key> <file.py> --name ... --task .... See the docs for a step-by-step guide.",
  },
  {
    question: "Can I use my own fine-tuned YOLO weights?",
    answer:
      "Yes. Import them with openeye pull ./best.pt --as mymodel (Ultralytics .pt files are auto-detected; pass --task for .onnx files), or from Hugging Face with openeye pull hf:org/repo:file.pt --as mymodel. They then work with openeye run, serve, and watch like any built-in model. For other architectures, write a custom adapter and register it with openeye register-adapter.",
  },
  {
    question: "Which models run on CPU vs GPU?",
    answer:
      "All detection models (YOLO, RF-DETR) run on both CPU and CUDA. Grounding DINO and SAM 2 strongly prefer GPU. Pick the device with --device (auto, cpu, cuda, mps) or use --backend coreml on Apple Silicon. VLM reasoning (Qwen2.5-VL) runs through Nebius Token Factory or OpenRouter, or locally with Ollama, llama.cpp or MLX.",
  },
  {
    question: "What is the model adapter pattern?",
    answer:
      "It is a plugin architecture that lets you swap any vision model without touching application code. Each model implements a shared interface, so the pipeline treats all models the same way.",
  },
  {
    question: "Can I run multiple models simultaneously?",
    answer:
      "Yes. The dual-layer architecture runs a fast detector (YOLO) on every frame and a VLM on a slower cadence in parallel. You can also chain models — openeye run grounding-dino+sam2 photo.jpg --prompt mug turns detections into masks — and one openeye serve process can host several models.",
  },
  {
    question: "How are planned models different from integrated ones?",
    answer:
      "Integrated models have full adapter implementations and are tested in the pipeline. Planned models have defined interfaces but are not yet production-ready. They are on the roadmap.",
  },
];
