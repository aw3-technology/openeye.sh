/**
 * Search-intent landing pages (/mcp-server-for-vision, /computer-vision-cli,
 * /compare, /object-detection-api). Rendered by pages/LandingPage.tsx,
 * prerendered and listed in sitemap.xml and llms.txt by scripts/prerender.mjs.
 *
 * Text fields accept inline Markdown (`code`, **bold**, [links](/path)).
 * Facts about OpenEye come from the CLI, docs and api/v1.ts; statements about
 * other tools stick to what their own docs say and avoid numbers we can't check.
 */
export type LandingBlock =
  | { type: "p"; text: string }
  | { type: "code"; code: string; label?: string }
  | { type: "list"; items: string[] }
  | { type: "table"; columns: string[]; rows: string[][] };

export interface LandingSection {
  heading: string;
  blocks: LandingBlock[];
}

export interface LandingPage {
  slug: string;
  /** <title>, ≤65 characters. */
  title: string;
  /** Meta description, ≤160 characters. */
  description: string;
  eyebrow: string;
  h1: string;
  /** One-sentence answer shown first (what AI search engines quote). */
  answer: string;
  sections: LandingSection[];
  faq: { q: string; a: string }[];
  related: { to: string; label: string }[];
  /** Show the Glama connector score badge (remote MCP listing). */
  glamaBadge?: boolean;
}

const LOCAL_MCP_TOOLS =
  "`openeye_list`, `openeye_pull`, `openeye_run`, `openeye_serve`, `openeye_servers`, `openeye_stop`, `openeye_health`, `openeye_bench`, `openeye_remove`, `openeye_nebius_stats`, `openeye_screenshot_detect`, `openeye_camera_snapshot`, `openeye_recall`, `openeye_memory_stats`";

export const landingPages: LandingPage[] = [
  {
    slug: "mcp-server-for-vision",
    title: "Object Detection MCP Server for Claude & Cursor | OpenEye",
    description:
      "Give Claude Code, Claude Desktop, Cursor, VS Code or Windsurf real computer vision: YOLO, SAM 2, depth and Grounding DINO over MCP, local or hosted.",
    eyebrow: "MCP server",
    h1: "An object detection MCP server for AI agents",
    answer:
      "The OpenEye MCP server gives Claude, Cursor and other MCP clients real computer vision tools (YOLO object detection, Grounding DINO, SAM 2 segmentation and Depth Anything) that run on your own machine, plus a hosted endpoint at https://openeye.sh/mcp that needs no install.",
    glamaBadge: true,
    sections: [
      {
        heading: "Why give an agent a vision model?",
        blocks: [
          {
            type: "p",
            text: "The best multimodal LLMs can now count and locate everyday objects, but they take seconds and cost more per image, and the picture has to leave your machine. A small detector does the same job faster and cheaper, locally if you like, and returns structured JSON you can check. With OpenEye's MCP server the agent decides what to look for and calls a real model: boxes, labels and confidence scores come back as data it can reason about.",
          },
        ],
      },
      {
        heading: "Option 1: local MCP server (free, runs on your machine)",
        blocks: [
          {
            type: "p",
            text: "Install the CLI with the `mcp` extra plus the model extras you want, then register `openeye-mcp` with your client. The server speaks stdio and reads images straight from your disk.",
          },
          { type: "code", label: "Install", code: 'pipx install "openeye-sh[mcp,yolo]"' },
          { type: "code", label: "Claude Code", code: "claude mcp add openeye -- openeye-mcp" },
          {
            type: "code",
            label: "Claude Desktop (claude_desktop_config.json), Cursor (.cursor/mcp.json), Windsurf (~/.codeium/windsurf/mcp_config.json)",
            code: `{
  "mcpServers": {
    "openeye": { "command": "openeye-mcp" }
  }
}`,
          },
          {
            type: "code",
            label: "VS Code (.vscode/mcp.json)",
            code: `{
  "servers": {
    "openeye": { "type": "stdio", "command": "openeye-mcp" }
  }
}`,
          },
          {
            type: "p",
            text: `Local tools: ${LOCAL_MCP_TOOLS}. Ask "pull yolov8 and tell me how many people are in ~/Pictures/team.jpg" and the agent calls \`openeye_pull\` then \`openeye_run\`. The server also has eight hosted \`openeye_api_*\` tools (detect, describe, depth, segment, OCR, embed, models, usage); add \`OPENEYE_API_KEY\` to the server's env to use them. Full setup and troubleshooting: [Claude skill and MCP docs](/docs/claude-skill).`,
          },
        ],
      },
      {
        heading: "Option 2: remote MCP server (no install)",
        blocks: [
          {
            type: "p",
            text: "Clients that support remote servers can connect to `https://openeye.sh/mcp` (Streamable HTTP) with an API key header. It exposes `openeye_api_detect` (RF-DETR Nano, 1 credit; open-vocabulary with a prompt, 3), `openeye_api_describe` (Qwen2.5-VL scene description, 3 credits), `openeye_api_models` (no key needed) and `openeye_api_usage`, plus `openeye_api_depth` (2), `openeye_api_segment` (4), `openeye_api_ocr` (2) and `openeye_api_embed` (1 per input) once their models are available on the hosted API (`tools/list` only offers what can run). Because it can't read your disk, images go in as `image_url` or `image_base64`.",
          },
          {
            type: "code",
            label: "Claude Code",
            code: 'claude mcp add --transport http openeye https://openeye.sh/mcp --header "Authorization: Bearer oe_your_key_here"',
          },
          {
            type: "code",
            label: "Cursor, VS Code, Windsurf and other remote-capable clients",
            code: `{
  "mcpServers": {
    "openeye": {
      "url": "https://openeye.sh/mcp",
      "headers": { "Authorization": "Bearer oe_your_key_here" }
    }
  }
}`,
          },
          {
            type: "p",
            text: "Keys come from [Dashboard → Settings → API keys](/dashboard/settings/api-keys); calls are billed and rate limited like the [hosted object detection API](/object-detection-api). The server doesn't do OAuth sign-in yet, so OAuth-only connectors can't use the keyed tools.",
          },
        ],
      },
      {
        heading: "Local or remote?",
        blocks: [
          {
            type: "table",
            columns: ["", "Local (openeye-mcp)", "Remote (openeye.sh/mcp)"],
            rows: [
              ["Install", "pipx install \"openeye-sh[mcp]\"", "None"],
              ["Cost", "Free, your hardware", "Credits per call"],
              ["Models", "YOLOv8, YOLO26 (detect, pose, classify), RF-DETR, Grounding DINO, Grounded SAM 2, SAM 2, Depth Anything V2, RapidOCR, YuNet, CLIP, SmolVLA, or your own weights", "RF-DETR detection and Qwen2.5-VL description; depth, segmentation, OCR, embeddings and open-vocabulary detection as configured"],
              ["Images", "Paths on your disk", "image_url or image_base64"],
              ["Transport", "stdio", "Streamable HTTP"],
              ["Best for", "Coding agents on your laptop, private images", "Hosted agents, no Python environment"],
            ],
          },
        ],
      },
      {
        heading: "An example session",
        blocks: [
          {
            type: "p",
            text: "Ask Claude Code: \"How many people are in ~/Pictures/team.jpg, and where is each one?\" With the local server registered, the agent typically calls `openeye_list` to see what's installed, `openeye_pull` with `model=\"yolov8\"` if the weights are missing, then `openeye_run` with the image path. It gets back the standard OpenEye JSON (labels, confidences and boxes normalized to 0–1) and answers from the numbers, for example \"4 people: two at the left edge, one in the center, one partly cut off on the right\", instead of guessing from pixels.",
          },
          {
            type: "p",
            text: "For something YOLO can't name, ask for it in words (\"find the safety vests\") and the agent can run `grounding-dino` with a prompt. For layout questions it can add `depth-anything` to see what's closer to the camera.",
          },
        ],
      },
      {
        heading: "Troubleshooting",
        blocks: [
          {
            type: "list",
            items: [
              "**The client can't find `openeye-mcp`.** GUI apps often don't inherit your shell's PATH. Use the full path from `which openeye-mcp` (macOS and Linux) or `where.exe openeye-mcp` (Windows) as the command.",
              "**A model fails with a missing dependency.** Each model family needs its extra, for example `pipx install \"openeye-sh[mcp,grounding]\"` for Grounding DINO. Reinstall with the extras you need.",
              "**Tools don't show up.** Restart the client after editing its config file; most clients read MCP config only at startup.",
              "**The hosted tools return 401 or 402.** Check that the key starts with `oe_` and that the account has credits; `openeye_api_models` works without a key, so use it to test the connection.",
            ],
          },
        ],
      },
      {
        heading: "What agents use it for",
        blocks: [
          {
            type: "list",
            items: [
              "Counting and locating objects in screenshots, photos or camera frames, with exact boxes.",
              "Checking a scene against a rule (\"is anyone inside the marked zone?\") before acting.",
              "Finding objects by description with Grounding DINO when they aren't standard classes.",
              "Batch-processing a folder of images and summarizing the JSON results.",
              "Starting `openeye serve` so other tools can stream frames to the same model.",
            ],
          },
        ],
      },
    ],
    faq: [
      {
        q: "Which MCP clients work with OpenEye?",
        a: "Any client that runs stdio MCP servers can use the local openeye-mcp server, including Claude Code, Claude Desktop, Cursor, VS Code and Windsurf. Clients that support remote Streamable HTTP servers with custom headers can use https://openeye.sh/mcp.",
      },
      {
        q: "Does the local MCP server send my images anywhere?",
        a: "No. The local tools run models on your machine. Only the openeye_api_* tools send images to the hosted API, and only if you set OPENEYE_API_KEY.",
      },
      {
        q: "Is the MCP server free?",
        a: "The local server and every local model are free and MIT licensed. The hosted tools cost credits: 1 per detection (3 with a text prompt), 2 for depth or OCR, 3 per description, 4 per segmentation and 1 per embedded input.",
      },
      {
        q: "Where is it listed?",
        a: "In the official MCP Registry as io.github.aw3-technology/openeye, and on Glama as both a server and a remote connector.",
      },
    ],
    related: [
      { to: "/docs/claude-skill", label: "MCP and Claude skill docs" },
      { to: "/blog/give-claude-vision-with-mcp", label: "How to give Claude vision with MCP" },
      { to: "/computer-vision-cli", label: "The OpenEye computer vision CLI" },
      { to: "/object-detection-api", label: "Hosted object detection API" },
    ],
  },

  {
    slug: "computer-vision-cli",
    title: "Computer Vision CLI: Run YOLO, SAM 2 & Depth Locally | OpenEye",
    description:
      "Pull, run and serve YOLO, RF-DETR, Grounding DINO, SAM 2 and Depth Anything from your terminal with one open-source CLI. JSON output, CPU or GPU.",
    eyebrow: "Computer vision CLI",
    h1: "One CLI for computer vision models",
    answer:
      "OpenEye is an open-source computer vision CLI: `openeye pull` downloads a model, `openeye run` prints detections, masks or depth as JSON, and `openeye serve` turns it into a REST and WebSocket API, for YOLO, RF-DETR, Grounding DINO, SAM 2, Depth Anything V2 and SmolVLA.",
    sections: [
      {
        heading: "Install",
        blocks: [
          {
            type: "p",
            text: "OpenEye needs Python 3.12 or later. Install it with pipx and add an extra for each model family you want: `yolo` (YOLOv8, YOLO26 detect/pose/classify), `rfdetr`, `grounding`, `depth`, `sam`, `grounded-sam`, `ocr`, `face`, `embedding`, `smolvla`, plus `camera` for live webcams and `mcp` for the MCP server.",
          },
          { type: "code", code: 'pipx install "openeye-sh[yolo,depth]"' },
        ],
      },
      {
        heading: "Pull, run, serve",
        blocks: [
          {
            type: "code",
            code: `openeye pull yolov8                 # download weights to ~/.openeye/models/
openeye run yolov8 photo.jpg        # JSON on stdout
openeye run yolov8 ./frames         # a folder -> JSON array
openeye run yolov8 clip.mp4 --track # video, with track IDs
openeye serve yolov8                # REST + WebSocket on 127.0.0.1:8000`,
          },
          {
            type: "p",
            text: "Every model returns the same JSON envelope (`model`, `task`, `image`, `objects`, `depth_map`, `segmentation_masks`, `vla_action`, `inference_ms`), with boxes normalized to 0–1. That means you can swap models without changing the code that reads results, and pipe one model's output into the next.",
          },
          {
            type: "code",
            label: "Compose with Unix tools",
            code: `openeye run yolov8 photo.jpg | jq '.objects[].label'
openeye run yolov8 photo.jpg | openeye run depth-anything -
openeye run grounding-dino shelf.jpg --prompt "cereal box . price tag"
openeye run grounding-dino+sam2 shelf.jpg --prompt "price tag"   # chain: boxes -> masks
openeye run yolov8 ./frames --format coco -o labels.json         # export a dataset
openeye run sam2 photo.jpg --visualize        # writes photo_masks.png`,
          },
        ],
      },
      {
        heading: "Models you can pull",
        blocks: [
          {
            type: "table",
            columns: ["Model", "CLI id", "Task", "Weights", "Hardware"],
            rows: [
              ["[YOLOv8](/models/yolov8)", "yolov8", "Object detection (80 COCO classes)", "~6 MB", "CPU, CUDA, Apple Silicon"],
              ["[YOLO26](/models/yolo26)", "yolo26", "Object detection (80 COCO classes)", "~6 MB", "CPU, CUDA, Apple Silicon"],
              ["[RF-DETR](/models/rfdetr)", "rfdetr", "Transformer detection, no NMS", "~120 MB", "CPU, CUDA"],
              ["[Grounding DINO](/models/grounding-dino)", "grounding-dino", "Open-vocabulary detection from text", "~341 MB", "CPU, CUDA"],
              ["[Depth Anything V2](/models/depth-anything)", "depth-anything", "Monocular depth", "~98 MB", "CPU, CUDA, Apple Silicon"],
              ["[SAM 2](/models/sam2)", "sam2", "Segment anything (automatic masks)", "~150 MB", "CPU, CUDA, Apple Silicon"],
              ["[SmolVLA](/models/smolvla)", "smolvla", "Vision-language-action", "~500 MB", "CPU, CUDA"],
              ["[YOLO26 Pose](/models/yolo26-pose)", "yolo26-pose", "Pose estimation (17 keypoints)", "~8 MB", "CPU, CUDA, Apple Silicon"],
              ["[YOLO26 Classify](/models/yolo26-cls)", "yolo26-cls", "Image classification (ImageNet)", "~6 MB", "CPU, CUDA, Apple Silicon"],
              ["[RapidOCR](/models/rapidocr)", "rapidocr", "OCR: text with boxes", "~32 MB", "CPU"],
              ["[YuNet Face](/models/yunet)", "yunet", "Face detection, optional blur", "<1 MB", "CPU"],
              ["[CLIP ViT-B/32](/models/clip)", "clip", "Image embeddings, zero-shot labels", "~605 MB", "CPU, CUDA, Apple Silicon"],
              ["[Grounded SAM 2](/models/grounded-sam2)", "grounded-sam2", "Text-prompted segmentation", "~845 MB", "CPU, CUDA"],
            ],
          },
        ],
      },
      {
        heading: "More than inference",
        blocks: [
          {
            type: "list",
            items: [
              "`openeye watch --models yolov8` shows live camera detections in the terminal; `--track`, `--zone` and `--line` count objects entering zones or crossing lines, `--rules` fires webhooks, Slack or MQTT, and `--safety` adds danger and caution zones. See [openeye watch](/docs/cli-watch).",
              "`openeye pull ./best.pt --as mymodel` imports your own weights (or `hf:org/repo:file`), and `openeye pack` / `openeye unpack` move models to air-gapped machines; `--offline` never touches the network.",
              "`openeye bench <model>` reports mean, median, P95 latency and FPS on your hardware. See [openeye bench](/docs/cli-bench).",
              "`openeye serve` exposes [REST endpoints](/docs/rest-endpoints) and [WebSocket streaming](/docs/ws-protocol), and the [dashboard](/dashboard) can connect to it.",
              "`openeye-mcp` lets AI agents call the same models over MCP. See the [MCP server for vision](/mcp-server-for-vision).",
              "`openeye api detect` calls the [hosted object detection API](/object-detection-api) when you don't want to run models locally, and `openeye doctor` checks your install, GPU, camera, models and MCP setup.",
            ],
          },
        ],
      },
      {
        heading: "Use it from scripts and services",
        blocks: [
          {
            type: "p",
            text: "Because results go to stdout as JSON, any language can call the CLI as a subprocess. For a long-running process, `openeye serve` keeps the model loaded and answers HTTP requests instead.",
          },
          {
            type: "code",
            label: "Python, calling the CLI",
            code: `import json, subprocess

out = subprocess.run(["openeye", "run", "yolov8", "photo.jpg"],
                     capture_output=True, text=True, check=True).stdout
result = json.loads(out)
people = [o for o in result["objects"] if o["label"] == "person"]
print(len(people), "people in", result["inference_ms"], "ms")`,
          },
          {
            type: "code",
            label: "Any language, calling openeye serve",
            code: `openeye serve yolov8 &
curl -X POST http://localhost:8000/predict -F "file=@photo.jpg"`,
          },
          {
            type: "p",
            text: "The server also exposes `/v1/detect` with the same request format as the hosted API, so code written against `https://openeye.sh/v1` can point at `http://localhost:8000/v1` instead, and a `/ws` WebSocket endpoint for streaming camera frames.",
          },
        ],
      },
      {
        heading: "Hardware and performance",
        blocks: [
          {
            type: "p",
            text: "Weights are downloaded once to `~/.openeye/models/` (or `$OPENEYE_HOME/models/`) and loaded from there. `--device` picks cpu, cuda or mps, and `--backend coreml` runs YOLO through Core ML on a Mac. The small detectors (YOLOv8 and YOLO26 nano) are a few megabytes and comfortable on a laptop CPU; Grounding DINO, SAM 2 and SmolVLA are hundreds of megabytes and benefit from a GPU. Rather than trusting someone else's numbers, run `openeye bench <model>` on your own machine: it reports mean, median, standard deviation, min, max and P95 latency, FPS, and the hardware it ran on. YOLOv8 also has a quantized int8 ONNX variant (`--variant quantized`) for CPU-only devices.",
          },
        ],
      },
      {
        heading: "How it compares",
        blocks: [
          {
            type: "p",
            text: "OpenEye wraps existing model runtimes (Ultralytics, Transformers, SAM 2, LeRobot, ONNX Runtime) behind one command and one output format. If you only need YOLO, the Ultralytics `yolo` command is the most direct option; if you need several model families, an MCP server or a self-hosted API, OpenEye saves the glue code. Detailed comparison: [OpenEye vs Ollama, Roboflow Inference and Ultralytics](/compare).",
          },
        ],
      },
    ],
    faq: [
      {
        q: "Is OpenEye free?",
        a: "Yes. The CLI, the local server and the MCP server are MIT licensed and run on your own hardware. Only the optional hosted API costs credits.",
      },
      {
        q: "Does it need a GPU?",
        a: "No. Every model runs on a CPU. NVIDIA CUDA is used when available, and YOLOv8, YOLO26, Depth Anything V2, SAM 2 and CLIP also use Apple Silicon (MPS).",
      },
      {
        q: "What operating systems are supported?",
        a: "macOS, Linux and Windows, anywhere Python 3.12+ and the model's runtime install.",
      },
      {
        q: "Can I add my own model?",
        a: "Yes. The registry can be extended and models are loaded through adapters; see Model Management and Model Adapters in the docs.",
      },
    ],
    related: [
      { to: "/docs/quickstart", label: "Quickstart" },
      { to: "/docs/cli-run", label: "openeye run reference" },
      { to: "/blog/run-yolo-locally-from-the-command-line", label: "How to run YOLO locally from the command line" },
      { to: "/models", label: "All models" },
    ],
  },

  {
    slug: "compare",
    title: "OpenEye vs Ollama, Roboflow Inference & Ultralytics CLI",
    description:
      "How OpenEye compares with Ollama for vision, Roboflow Inference and the Ultralytics CLI: what each runs, how you call it, and when to pick which.",
    eyebrow: "Compare",
    h1: "OpenEye vs Ollama, Roboflow Inference and Ultralytics",
    answer:
      "Ollama runs vision-language models that answer in text; OpenEye runs dedicated detection, segmentation and depth models (YOLO, Grounding DINO, SAM 2, Depth Anything) that return structured JSON with boxes and masks, from one CLI with a REST API and an MCP server.",
    sections: [
      {
        heading: "At a glance",
        blocks: [
          {
            type: "table",
            columns: ["", "OpenEye", "Ollama (vision)", "Roboflow Inference", "Ultralytics CLI"],
            rows: [
              ["Main job", "Run CV models locally for agents and robots", "Run LLMs and VLMs locally", "Serve CV models and workflows", "Train and run YOLO models"],
              ["Model types", "Detection, open-vocabulary detection, segmentation, depth, pose, classification, OCR, faces, embeddings, VLA", "Vision-language models (e.g. LLaVA, Llama 3.2 Vision, Qwen2.5-VL, Gemma 3)", "Many CV models, including Roboflow-trained ones", "Ultralytics YOLO family"],
              ["Output", "JSON: boxes, masks, depth maps, actions", "Generated text", "JSON predictions", "Predictions and annotated files"],
              ["Interface", "CLI, REST, WebSocket, MCP", "CLI and REST API", "Python SDK and HTTP server", "CLI and Python"],
              ["Training", "No (uses pretrained weights)", "No", "Via the Roboflow platform", "Yes"],
              ["Hosted option", "openeye.sh/v1 and remote MCP", "Not the focus", "Yes, Roboflow's hosted API", "Via Ultralytics HUB"],
            ],
          },
          {
            type: "p",
            text: "Details about other tools summarize their public documentation and can change; check each project's docs before deciding.",
          },
        ],
      },
      {
        heading: "OpenEye vs Ollama for vision",
        blocks: [
          {
            type: "p",
            text: "Ollama is the easiest way to run open LLMs locally, and it supports vision-language models: give it an image and a question and it answers in text. That's the right tool for captioning, visual Q&A and reading screenshots.",
          },
          {
            type: "p",
            text: "OpenEye covers the other half of computer vision: models that return measurements rather than prose. YOLO gives every object's class, confidence and box in milliseconds; SAM 2 gives pixel masks; Depth Anything gives a depth map. Agents and robots need those numbers to count, track and avoid things. The two work well together: OpenEye for detection and geometry, a VLM for open-ended questions (OpenEye's hosted `/v1/describe` and its [OpenRouter VLM integration](/docs/vlm-openrouter) cover that side too).",
          },
        ],
      },
      {
        heading: "OpenEye vs Roboflow Inference",
        blocks: [
          {
            type: "p",
            text: "Roboflow Inference is a mature inference server tied into Roboflow's platform for labeling, training and deploying custom models, with a hosted API and workflow builder. If you train custom detectors on Roboflow, it's the natural way to serve them.",
          },
          {
            type: "p",
            text: "OpenEye is lighter and terminal-first: no account needed for local use, a pull/run/serve workflow modeled on package managers, one JSON format across model families, and a built-in MCP server so coding agents can use vision directly. It doesn't do labeling or training.",
          },
        ],
      },
      {
        heading: "OpenEye vs the Ultralytics CLI",
        blocks: [
          {
            type: "p",
            text: "The Ultralytics `yolo` command trains, validates, exports and runs YOLO models, and it's the reference implementation for that family. OpenEye actually uses the Ultralytics package to run its YOLO models, so detection quality for YOLOv8 is the same.",
          },
          {
            type: "p",
            text: "What OpenEye adds is breadth and integration: the same commands for Grounding DINO, SAM 2, Depth Anything, RF-DETR and SmolVLA; JSON on stdout that pipes between models; `openeye serve` for REST and WebSocket; and the MCP server. If you only need YOLO and want to train, use Ultralytics directly. Note that the Ultralytics package is AGPL-3.0 licensed (with a commercial license available), and that applies when you use OpenEye's YOLO models too.",
          },
        ],
      },
      {
        heading: "Coming from the Ultralytics CLI",
        blocks: [
          {
            type: "p",
            text: "The commands map closely. Ultralytics passes options as `key=value` arguments; OpenEye uses a model id and flags.",
          },
          {
            type: "table",
            columns: ["Task", "Ultralytics", "OpenEye"],
            rows: [
              ["Detect objects in an image", "yolo detect predict model=yolov8n.pt source=img.jpg", "openeye run yolov8 img.jpg"],
              ["Confidence threshold", "conf=0.5", "--confidence 0.5"],
              ["Save an annotated image", "save=True", "--visualize"],
              ["A folder of images", "source=./frames", "openeye run yolov8 ./frames"],
              ["Serve over HTTP", "Not built in", "openeye serve yolov8"],
              ["Train a model", "yolo detect train ...", "Not supported (use Ultralytics)"],
            ],
          },
          {
            type: "p",
            text: "A practical split many teams use: train and export with Ultralytics, then run, serve and expose the model to agents with OpenEye alongside segmentation and depth models.",
          },
        ],
      },
      {
        heading: "Using a VLM and a detector together",
        blocks: [
          {
            type: "p",
            text: "Detectors and VLMs fail in different ways. A detector's mistakes are limited to its class list and come with confidence scores you can threshold, but it can't explain a scene; a VLM can explain almost anything but may miscount or invent details. Running a detector first and handing its JSON to the language model as context gives you both: measurable counts and positions, plus reasoning. OpenEye's agent loop (`openeye agent`) combines detection with optional VLM reasoning, and over MCP an assistant can do the same on demand.",
          },
        ],
      },
      {
        heading: "When to choose OpenEye",
        blocks: [
          {
            type: "list",
            items: [
              "You want an AI agent (Claude, Cursor, your own) to call real vision models through MCP.",
              "You need several model types (detection, segmentation, depth) behind one interface.",
              "You want structured JSON you can pipe, store or feed to a planner.",
              "You want to self-host for free and optionally fall back to a hosted API.",
            ],
          },
        ],
      },
    ],
    faq: [
      {
        q: "Can Ollama do object detection?",
        a: "Ollama runs vision-language models, which can describe objects in text but don't return calibrated bounding boxes like a detector. For boxes, masks or depth, use a model such as YOLO, SAM 2 or Depth Anything, which OpenEye runs.",
      },
      {
        q: "Can I use OpenEye and Ollama together?",
        a: "Yes. Run detection with OpenEye and pass the JSON to a local LLM or VLM in Ollama for reasoning; agents can call both through MCP.",
      },
      {
        q: "Does OpenEye train models?",
        a: "No. It runs pretrained weights. Train with Ultralytics or Roboflow, then add the model to OpenEye's registry with an adapter.",
      },
    ],
    related: [
      { to: "/computer-vision-cli", label: "The OpenEye computer vision CLI" },
      { to: "/mcp-server-for-vision", label: "MCP server for vision" },
      { to: "/blog/openeye-vs-proprietary-vision-stacks", label: "OpenEye vs proprietary vision stacks" },
      { to: "/models", label: "Model catalog" },
    ],
  },

  {
    slug: "object-detection-api",
    title: "Object Detection API for AI Agents | OpenEye",
    description:
      "A hosted object detection API at openeye.sh/v1: send an image, get labeled boxes as JSON. RF-DETR Nano for 1 credit per call, OpenAPI spec, curl and Python.",
    eyebrow: "Hosted API",
    h1: "An object detection API built for agents",
    answer:
      "OpenEye's hosted API at https://openeye.sh/v1 takes an image (upload, URL or base64) and returns RF-DETR Nano detections as JSON, with labels, confidence scores and normalized boxes, for 1 credit per call, plus Qwen2.5-VL scene descriptions for 3 credits.",
    sections: [
      {
        heading: "Endpoints",
        blocks: [
          {
            type: "table",
            columns: ["Endpoint", "What it does", "Cost"],
            rows: [
              ["POST /v1/detect", "RF-DETR Nano object detection, 80 COCO classes", "1 credit"],
              ["POST /v1/describe", "Scene description or visual Q&A with Qwen2.5-VL", "3 credits"],
              ["POST /v1/detect + prompt", "Open-vocabulary detection with OWLv2 (when available)", "3 credits"],
              ["POST /v1/depth", "Depth Anything V2 depth map (when available)", "2 credits"],
              ["POST /v1/segment", "SAM 2 masks from boxes or points (when available)", "4 credits"],
              ["POST /v1/ocr", "RapidOCR text lines with boxes (when available)", "2 credits"],
              ["POST /v1/embed", "CLIP image and text embeddings (when available)", "1 credit per input"],
              ["POST /v1/batch", "One task over up to 32 images", "20% off"],
              ["POST /v1/uploads", "Presigned upload for images over 4 MB", "Free"],
              ["GET /v1/models", "Hosted models, credit costs and availability (public)", "Free"],
              ["GET /v1/usage", "Your calls and credits by endpoint, key and day", "Free"],
              ["GET /openapi.json", "OpenAPI 3.1 spec (public)", "Free"],
            ],
          },
          {
            type: "p",
            text: "Authenticate with `Authorization: Bearer oe_...`; create keys under [Dashboard → Settings → API keys](/dashboard/settings/api-keys) and buy credits under Credits. Each key allows 60 billed requests per minute, calls that fail aren't charged, and an `Idempotency-Key` header makes retries safe. The \"when available\" endpoints run once their model is configured on the hosted API: `GET /v1/models` shows `available: true`, and until then they answer 503 without charging. Streaming is self-hosted only, via the [CLI](/computer-vision-cli).",
          },
        ],
      },
      {
        heading: "Detect objects with curl",
        blocks: [
          {
            type: "code",
            code: `curl -X POST https://openeye.sh/v1/detect \\
  -H "Authorization: Bearer $OPENEYE_API_KEY" \\
  -F "file=@photo.jpg" -F "confidence=0.3"`,
          },
          {
            type: "code",
            label: "Or pass an image URL as JSON",
            code: `curl -X POST https://openeye.sh/v1/detect \\
  -H "Authorization: Bearer $OPENEYE_API_KEY" \\
  -H "Content-Type: application/json" \\
  -d '{"image_url": "https://example.com/street.jpg"}'`,
          },
          {
            type: "code",
            label: "Response",
            code: `{
  "model": "rfdetr-nano",
  "objects": [
    { "label": "person", "confidence": 0.9512,
      "bbox": { "x": 0.1234, "y": 0.2345, "w": 0.3456, "h": 0.4567 } }
  ],
  "image": { "width": 1920, "height": 1080 },
  "inference_ms": 14.23,
  "credits_used": 1
}`,
          },
          {
            type: "p",
            text: "Boxes are normalized to 0–1 (`x`, `y` is the top-left corner), so they don't depend on image size. Images can be JPEG or PNG under 4 MB, sent as a multipart `file`, JSON `image_url` / `image_base64`, or a raw `image/jpeg` / `image/png` body.",
          },
        ],
      },
      {
        heading: "Python",
        blocks: [
          {
            type: "code",
            code: `import os, requests

resp = requests.post(
    "https://openeye.sh/v1/detect",
    headers={"Authorization": f"Bearer {os.environ['OPENEYE_API_KEY']}"},
    files={"file": open("photo.jpg", "rb")},
    data={"confidence": 0.3},
)
resp.raise_for_status()
for obj in resp.json()["objects"]:
    print(obj["label"], obj["confidence"], obj["bbox"])`,
          },
        ],
      },
      {
        heading: "Detect or describe?",
        blocks: [
          {
            type: "p",
            text: "Use `/v1/detect` when you need numbers: how many, where, how confident. It's fast, costs 1 credit and returns the same structure every time, which makes it easy to check in code (\"alert if a person's box overlaps this zone\"). Use `/v1/describe` when you need language: what's happening, whether something looks wrong, or an answer to a specific question. It runs a 72B vision-language model, costs 3 credits and returns free text capped at 512 tokens. Agents often call detect first and only escalate to describe when the detections are ambiguous.",
          },
        ],
      },
      {
        heading: "Ask a question about an image",
        blocks: [
          {
            type: "code",
            code: `curl -X POST https://openeye.sh/v1/describe \\
  -H "Authorization: Bearer $OPENEYE_API_KEY" \\
  -F "file=@scene.jpg" \\
  -F "prompt=Is anyone standing near the robot arm?"`,
          },
        ],
      },
      {
        heading: "Node.js",
        blocks: [
          {
            type: "code",
            code: `import { readFile } from "node:fs/promises";

const form = new FormData();
form.append("file", new Blob([await readFile("photo.jpg")], { type: "image/jpeg" }), "photo.jpg");

const resp = await fetch("https://openeye.sh/v1/detect", {
  method: "POST",
  headers: { Authorization: \`Bearer \${process.env.OPENEYE_API_KEY}\` },
  body: form,
});
if (!resp.ok) throw new Error(\`\${resp.status}: \${(await resp.json()).error}\`);
const data = await resp.json();
console.log(data.objects.map((o) => o.label));`,
          },
        ],
      },
      {
        heading: "Errors",
        blocks: [
          {
            type: "p",
            text: "Errors come back as JSON with an `error` message and a standard status code, so agents can react to them. Failed calls aren't charged.",
          },
          {
            type: "table",
            columns: ["Status", "Meaning", "What to do"],
            rows: [
              ["400", "Missing or unreadable image, bad confidence value, or an image URL that can't be fetched", "Check the request body"],
              ["401", "Missing, malformed or unknown API key", "Send Authorization: Bearer oe_..."],
              ["402", "Not enough credits", "Buy credits in the dashboard"],
              ["413", "Image over 4 MB (or a PNG over 25 megapixels)", "Resize or compress the image"],
              ["415", "Not a JPEG or PNG, or an unsupported body type", "Send multipart, JSON or a raw image body"],
              ["429", "Over 60 requests per minute for this key", "Back off and retry"],
            ],
          },
          {
            type: "p",
            text: "Every status is described in the [error codes reference](/docs/error-codes).",
          },
        ],
      },
      {
        heading: "Built for agents",
        blocks: [
          {
            type: "list",
            items: [
              "The same tools are available over MCP at `https://openeye.sh/mcp`, so Claude Code, Cursor and other clients can call detection directly. See the [MCP server for vision](/mcp-server-for-vision).",
              "The [OpenAPI spec](/openapi.json) lets agent frameworks generate a client automatically.",
              "From the terminal: `openeye api detect photo.jpg` with `OPENEYE_API_KEY` set.",
              "Need more models or no per-call cost? Run a detector locally with `openeye serve rfdetr` or `openeye serve yolov8`, which expose compatible `/v1` routes.",
            ],
          },
        ],
      },
    ],
    faq: [
      {
        q: "How much does the object detection API cost?",
        a: "1 credit per detection call (3 with a text prompt) and 3 credits per description call; depth and OCR cost 2, segmentation 4 and embeddings 1 per input. /v1/batch takes 20% off. Credits are bought in the dashboard; failed calls aren't charged. See the pricing page for current packs.",
      },
      {
        q: "What objects can it detect?",
        a: "The 80 COCO classes that RF-DETR Nano is trained on, such as person, car, bicycle, dog, chair, laptop and cup. For arbitrary objects, pass a `prompt` (open-vocabulary detection, 3 credits, when GET /v1/models lists owlv2 as available) or self-host Grounding DINO with the OpenEye CLI.",
      },
      {
        q: "Can I call it from the browser?",
        a: "Technically yes (the API sends open CORS headers), but an API key in front-end code is visible to every visitor and can be used to spend your credits. Call it from a server, CLI or agent and keep the key secret.",
      },
      {
        q: "What are the rate limits?",
        a: "60 billed requests per minute per API key, over a sliding window. GET /v1/models, GET /v1/usage and POST /v1/uploads aren't rate limited.",
      },
    ],
    related: [
      { to: "/docs/hosted-detect", label: "POST /v1/detect reference" },
      { to: "/docs/hosted-describe", label: "POST /v1/describe reference" },
      { to: "/docs/rate-limits", label: "Rate limits" },
      { to: "/pricing", label: "Pricing" },
    ],
  },
];

export function getLandingPage(slug: string): LandingPage | undefined {
  return landingPages.find((p) => p.slug === slug);
}
