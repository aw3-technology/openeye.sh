/**
 * Long-form copy for /models/:slug. Every claim here is backed by the CLI
 * (cli/openeye_ai/models.yaml, adapters/, schema.py): weights, extras, output
 * fields and options. No benchmark numbers: /models links the published ones.
 */
export interface ModelFaq {
  q: string;
  a: string;
}

export interface ModelPageContent {
  /** What the model does and how OpenEye runs it (one paragraph). */
  overview: string;
  /** Example `openeye run` output, shaped exactly like PredictionResult. */
  outputExample: string;
  /** Which output fields this model fills, and how to read them. */
  outputNotes: string;
  /** Extra run examples beyond the basic one. */
  moreExamples: { label: string; code: string }[];
  useWhen: string[];
  /** Registry slugs to reach for instead, with the reason. */
  alternatives: { slug: string; why: string }[];
  /** Model-specific hardware notes (supplements the registry flags). */
  hardwareNotes: string;
  faq: ModelFaq[];
}

const detectionNotes =
  "Detection models fill objects: one entry per detection with a label, a confidence between 0 and 1, and a bbox whose x, y, w and h are normalized to the image (0–1), so multiply by image.width and image.height for pixels. inference_ms is the model time for this image.";

export const modelPageContent: Record<string, ModelPageContent> = {
  yolov8: {
    overview:
      "YOLOv8 is Ultralytics' single-stage object detector, trained on the 80 COCO classes (people, vehicles, animals, furniture, kitchen items and more). OpenEye ships the nano checkpoint (yolov8n.pt, about 6 MB), which is small enough to run on a laptop CPU and fast enough for live camera feeds. It's the default model in OpenEye's examples and the model behind the hosted POST /v1/detect endpoint, so local and hosted results line up.",
    outputExample: `{
  "model": "yolov8",
  "task": "detection",
  "timestamp": "2026-12-06T18:00:00.000000+00:00",
  "image": { "width": 1280, "height": 720, "source": "photo.jpg" },
  "objects": [
    { "label": "person", "confidence": 0.91, "bbox": { "x": 0.42, "y": 0.18, "w": 0.21, "h": 0.74 } },
    { "label": "laptop", "confidence": 0.87, "bbox": { "x": 0.08, "y": 0.55, "w": 0.27, "h": 0.22 } }
  ],
  "depth_map": null,
  "segmentation_masks": null,
  "vla_action": null,
  "inference_ms": 38.4
}`,
    outputNotes: detectionNotes,
    moreExamples: [
      { label: "Keep only confident detections", code: "openeye run yolov8 photo.jpg --confidence 0.5" },
      { label: "Quantized ONNX variant (int8, ~3 MB)", code: 'pipx install "openeye-sh[yolo,onnx]"\nopeneye pull yolov8 --variant quantized\nopeneye run yolov8 photo.jpg --variant quantized' },
      { label: "Count people in every image in a folder", code: "openeye run yolov8 ./frames | jq '[.[] | [.objects[] | select(.label == \"person\")] | length]'" },
    ],
    useWhen: [
      "You need the 80 everyday COCO classes and want results in tens of milliseconds.",
      "You want a live camera loop (openeye watch) on a laptop or edge box.",
      "You want local results that match the hosted /v1/detect API.",
    ],
    alternatives: [
      { slug: "grounding-dino", why: "find objects that aren't COCO classes by describing them in text" },
      { slug: "rfdetr", why: "a transformer detector without NMS post-processing" },
      { slug: "sam2", why: "pixel masks instead of boxes" },
    ],
    hardwareNotes:
      "Runs on CPU, NVIDIA CUDA and Apple Silicon (MPS). The quantized variant runs through ONNX Runtime and is the lightest option for CPU-only machines.",
    faq: [
      { q: "Which YOLOv8 size does OpenEye use?", a: "The nano model, yolov8n.pt (about 6 MB). A quantized int8 ONNX variant is available with openeye pull yolov8 --variant quantized." },
      { q: "What classes can YOLOv8 detect?", a: "The 80 COCO classes, such as person, car, dog, chair, laptop and cup. For anything else, use Grounding DINO with a text prompt." },
      { q: "Is the hosted API the same model?", a: "Yes. POST https://openeye.sh/v1/detect runs YOLOv8n by default and returns the same objects format, for 1 credit per call; pass model to pick yolov8s, yolov8m or a YOLO11 size when GET /v1/models lists it available." },
      { q: "Do I need a GPU?", a: "No. YOLOv8n runs on a CPU; CUDA and Apple Silicon are used automatically when available." },
    ],
  },

  yolo26: {
    overview:
      "The yolo26 entry is OpenEye's slot for the newest YOLO generation from Ultralytics: a single-stage detector for the 80 COCO classes, tuned for speed. OpenEye ships the nano checkpoint (yolo26n.pt, about 6 MB) from Ultralytics' YOLO26 release. It runs through the same Ultralytics runtime as YOLOv8, so you can swap one for the other without changing any code that reads the output.",
    outputExample: `{
  "model": "yolo26",
  "task": "detection",
  "timestamp": "2026-12-06T18:00:00.000000+00:00",
  "image": { "width": 1920, "height": 1080, "source": "street.jpg" },
  "objects": [
    { "label": "car", "confidence": 0.89, "bbox": { "x": 0.11, "y": 0.52, "w": 0.24, "h": 0.17 } },
    { "label": "bicycle", "confidence": 0.71, "bbox": { "x": 0.63, "y": 0.58, "w": 0.09, "h": 0.14 } }
  ],
  "depth_map": null,
  "segmentation_masks": null,
  "vla_action": null,
  "inference_ms": 31.2
}`,
    outputNotes: detectionNotes,
    moreExamples: [
      { label: "Save an annotated copy with boxes drawn", code: "openeye run yolo26 street.jpg --visualize   # writes street_annotated.png" },
      { label: "Pipe detections into depth estimation", code: "openeye run yolo26 street.jpg | openeye run depth-anything -" },
    ],
    useWhen: [
      "You want the newest small YOLO checkpoint OpenEye ships (YOLO26 nano).",
      "You already use YOLOv8 output and want to compare a newer model on the same images.",
      "You need COCO detection on CPU, CUDA or Apple Silicon.",
    ],
    alternatives: [
      { slug: "yolov8", why: "the model the hosted API runs, with a quantized ONNX variant" },
      { slug: "grounding-dino", why: "open-vocabulary detection from text prompts" },
      { slug: "rfdetr", why: "a detection transformer without NMS" },
    ],
    hardwareNotes: "Runs on CPU, NVIDIA CUDA and Apple Silicon (MPS) through the Ultralytics runtime (install extra: yolo).",
    faq: [
      { q: "Is this really YOLO26?", a: "Yes. openeye pull yolo26 downloads yolo26n.pt from Ultralytics/YOLO26 on Hugging Face and checks its SHA-256. Earlier OpenEye releases shipped YOLO11 nano weights under this name; run openeye pull yolo26 --force to replace them." },
      { q: "How is it different from YOLOv8?", a: "Same 80 COCO classes, same output format, newer architecture. Run both on your own images with openeye bench and compare." },
      { q: "Which extra do I install?", a: "openeye-sh[yolo], the same as YOLOv8." },
    ],
  },

  rfdetr: {
    overview:
      "RF-DETR is Roboflow's real-time detection transformer. Unlike YOLO models it predicts a fixed set of boxes directly, so there's no non-maximum suppression (NMS) step to tune. OpenEye runs the base checkpoint (rfdetr-base, about 120 MB) through the rfdetr package and returns its detections in the same objects format as every other detector.",
    outputExample: `{
  "model": "rfdetr",
  "task": "detection",
  "timestamp": "2026-12-06T18:00:00.000000+00:00",
  "image": { "width": 1280, "height": 960, "source": "warehouse.jpg" },
  "objects": [
    { "label": "person", "confidence": 0.88, "bbox": { "x": 0.37, "y": 0.21, "w": 0.15, "h": 0.66 } },
    { "label": "truck", "confidence": 0.76, "bbox": { "x": 0.55, "y": 0.33, "w": 0.4, "h": 0.42 } }
  ],
  "depth_map": null,
  "segmentation_masks": null,
  "vla_action": null,
  "inference_ms": 142.7
}`,
    outputNotes: detectionNotes,
    moreExamples: [
      { label: "Benchmark it against YOLO on your hardware", code: "openeye bench rfdetr\nopeneye bench yolov8" },
      { label: "Write results to a file", code: "openeye run rfdetr warehouse.jpg -o detections.json" },
    ],
    useWhen: [
      "You want a transformer detector and don't want to tune NMS thresholds.",
      "Crowded scenes where overlapping boxes are a problem for NMS-based detectors.",
      "You have an NVIDIA GPU or are fine with CPU speeds.",
    ],
    alternatives: [
      { slug: "yolov8", why: "a much smaller model (6 MB) that also runs on Apple Silicon" },
      { slug: "grounding-dino", why: "detection of arbitrary objects named in a prompt" },
      { slug: "sam2", why: "segmentation masks" },
    ],
    hardwareNotes:
      "Runs on CPU and NVIDIA CUDA. The registry doesn't mark Apple Silicon (MPS) as supported, so on a Mac it runs on the CPU.",
    faq: [
      { q: "What does 'without NMS' mean?", a: "YOLO-style detectors produce many overlapping candidate boxes and remove duplicates with non-maximum suppression. A DETR-style model predicts the final set of boxes directly, so there's no NMS threshold to tune." },
      { q: "Which extra do I install?", a: "openeye-sh[rfdetr], which pulls in the rfdetr package." },
      { q: "Does it run on a Mac?", a: "Yes, on the CPU. MPS acceleration isn't enabled for this model in the registry." },
    ],
  },

  "grounding-dino": {
    overview:
      "Grounding DINO is an open-vocabulary detector: instead of a fixed class list, you describe what to find in plain text and it returns boxes for matching objects. That makes it the model to use for things YOLO was never trained on (\"forklift\", \"safety vest\", \"coffee mug with a logo\"). OpenEye runs the tiny checkpoint from IDEA Research (grounding-dino-tiny, about 341 MB) through Hugging Face Transformers and keeps detections above a 0.3 score.",
    outputExample: `{
  "model": "grounding-dino",
  "task": "detection",
  "timestamp": "2026-12-06T18:00:00.000000+00:00",
  "image": { "width": 1024, "height": 768, "source": "image.jpg" },
  "objects": [
    { "label": "red cup", "confidence": 0.62, "bbox": { "x": 0.58, "y": 0.47, "w": 0.08, "h": 0.12 } }
  ],
  "depth_map": null,
  "segmentation_masks": null,
  "vla_action": null,
  "inference_ms": 512.3
}`,
    outputNotes:
      "Labels come from your prompt text, so they're whatever words matched. Without --prompt the model searches for \"object\". " +
      detectionNotes,
    moreExamples: [
      { label: "Several object types at once (separate them with periods)", code: 'openeye run grounding-dino shelf.jpg --prompt "cereal box . milk carton . price tag"' },
      { label: "Prompted detection over the REST API", code: 'openeye serve grounding-dino\ncurl -X POST "http://localhost:8000/predict?prompt=safety%20vest" -F "file=@site.jpg"' },
    ],
    useWhen: [
      "The objects you care about aren't in the 80 COCO classes.",
      "An agent decides at runtime what to look for and passes it as text.",
      "You're prototyping a detector before collecting training data.",
    ],
    alternatives: [
      { slug: "yolov8", why: "much faster when COCO classes are enough" },
      { slug: "sam2", why: "masks for everything in the image, without a prompt" },
      { slug: "rfdetr", why: "a fixed-class transformer detector" },
    ],
    hardwareNotes:
      "Runs on CPU and NVIDIA CUDA. It's a larger model than YOLO, so expect noticeably slower CPU inference; Apple Silicon isn't enabled for it in the registry, so it uses the CPU on a Mac.",
    faq: [
      { q: "How do I pass the text prompt?", a: "With openeye run grounding-dino image.jpg --prompt \"red cup\", the prompt query parameter on POST /predict, or the prompt argument of the openeye_run MCP tool." },
      { q: "Can I search for several things at once?", a: "Yes. Separate phrases with periods, for example \"person . helmet . ladder\"." },
      { q: "Which extra do I install?", a: "openeye-sh[grounding], which installs Transformers, PyTorch and Accelerate." },
      { q: "What confidence threshold does it use?", a: "Detections below 0.3 are dropped by the adapter; --confidence can raise that further." },
    ],
  },

  "depth-anything": {
    overview:
      "Depth Anything V2 estimates depth from a single ordinary camera image: no stereo rig or depth sensor needed. OpenEye runs the small checkpoint (Depth-Anything-V2-Small-hf, about 98 MB) through Hugging Face Transformers and returns a relative depth map as a PNG, which robots and agents can use to tell what's near and what's far.",
    outputExample: `{
  "model": "depth-anything",
  "task": "depth",
  "timestamp": "2026-12-06T18:00:00.000000+00:00",
  "image": { "width": 640, "height": 480, "source": "scene.png" },
  "objects": [],
  "depth_map": "iVBORw0KGgoAAAANSUhEUgAAAoAAAAHgCAAAAAD...",
  "segmentation_masks": null,
  "vla_action": null,
  "inference_ms": 214.9
}`,
    outputNotes:
      "depth_map is a base64-encoded grayscale PNG the size of the input image. Values are relative depth (brighter is closer), not meters, so compare regions within one image rather than across images. objects stays empty unless you piped in detections from a detector.",
    moreExamples: [
      { label: "Save the depth map next to the image", code: "openeye run depth-anything scene.png --visualize   # writes scene_depth.png" },
      { label: "Detections plus depth in one pipeline", code: "openeye run yolov8 scene.png | openeye run depth-anything -" },
      { label: "Live camera with detection and depth", code: 'pipx install "openeye-sh[yolo,depth,camera]"\nopeneye watch --models yolov8,depth-anything' },
    ],
    useWhen: [
      "You need to know which objects are closer to the camera.",
      "You have a single RGB camera and no depth sensor.",
      "You want depth as an input to a robot's obstacle avoidance or an agent's spatial reasoning.",
    ],
    alternatives: [
      { slug: "yolov8", why: "what the objects are (combine both in one pipeline)" },
      { slug: "sam2", why: "object outlines rather than distance" },
    ],
    hardwareNotes: "Runs on CPU, NVIDIA CUDA and Apple Silicon (MPS).",
    faq: [
      { q: "Is the depth in meters?", a: "No. Depth Anything V2 Small produces relative depth: it ranks what's nearer and farther within the image, but the values aren't calibrated distances." },
      { q: "How do I view the depth map?", a: "Add --visualize to save <image>_depth.png, or decode the base64 depth_map field from the JSON." },
      { q: "Which extra do I install?", a: "openeye-sh[depth], which installs Transformers, PyTorch and Accelerate." },
      { q: "Can I combine depth with detection?", a: "Yes. Pipe a detector's JSON into it (openeye run yolov8 scene.png | openeye run depth-anything -) and the result keeps the objects alongside the depth map, or run both live with openeye watch --models yolov8,depth-anything." },
    ],
  },

  sam2: {
    overview:
      "SAM 2 (Segment Anything 2) from Meta outlines every object in an image as a pixel mask, without being told what to look for. OpenEye runs the small Hiera checkpoint (sam2_hiera_small.pt, about 150 MB) with SAM 2's automatic mask generator and returns one mask per region it finds, with its area, bounding box and a stability score.",
    outputExample: `{
  "model": "sam2",
  "task": "segmentation",
  "timestamp": "2026-12-06T18:00:00.000000+00:00",
  "image": { "width": 1024, "height": 768, "source": "photo.jpg" },
  "objects": [],
  "depth_map": null,
  "segmentation_masks": [
    {
      "mask": "iVBORw0KGgoAAAANSUhEUgAABAAAAAMACAAAAAD...",
      "area": 48211,
      "bbox": { "x": 0.31, "y": 0.22, "w": 0.18, "h": 0.35 },
      "stability_score": 0.97
    }
  ],
  "vla_action": null,
  "inference_ms": 1840.6
}`,
    outputNotes:
      "segmentation_masks has one entry per region: mask is a base64 grayscale PNG (white = inside), area is in pixels, bbox is normalized 0–1 like the detectors, and stability_score shows how stable the mask is (higher is better). Masks have no class labels; combine SAM 2 with a detector when you need to know what each region is.",
    moreExamples: [
      { label: "Save an overlay with every mask drawn", code: "openeye run sam2 photo.jpg --visualize   # writes photo_masks.png" },
      { label: "Count regions larger than 10,000 pixels", code: "openeye run sam2 photo.jpg | jq '[.segmentation_masks[] | select(.area > 10000)] | length'" },
    ],
    useWhen: [
      "You need exact object outlines, not boxes.",
      "You want to segment an image without knowing the object classes in advance.",
      "You're building masks for cropping, measuring areas or labeling data.",
    ],
    alternatives: [
      { slug: "yolov8", why: "fast labeled boxes for COCO classes" },
      { slug: "grounding-dino", why: "boxes for objects you name in text" },
      { slug: "depth-anything", why: "per-pixel depth instead of regions" },
    ],
    hardwareNotes:
      "Runs on CPU, NVIDIA CUDA and Apple Silicon (MPS). Automatic mask generation evaluates many candidate regions per image, so it's much slower than a detector, especially on CPU.",
    faq: [
      { q: "Can I prompt SAM 2 with a point or box?", a: "With boxes, yes: chain it after a detector (openeye run yolov8+sam2 photo.jpg, or grounding-dino+sam2 with --prompt) and each detection box becomes a SAM 2 prompt, one mask per object. On its own, openeye run sam2 uses the automatic mask generator, which segments everything. The hosted POST /v1/segment also takes boxes and points." },
      { q: "Do the masks have labels?", a: "No. SAM 2 finds regions, not classes. Run a detector on the same image to name them." },
      { q: "Which extra do I install?", a: "openeye-sh[sam], which installs the sam2 package and PyTorch." },
    ],
  },

  smolvla: {
    overview:
      "SmolVLA is a small vision-language-action (VLA) model from Hugging Face's LeRobot project: it maps a camera observation to a robot action vector. OpenEye loads the base checkpoint (lerobot/smolvla_base, about 500 MB) through LeRobot, resizes the camera frame to 224×224 and returns the policy's action as a list of numbers, so you can experiment with VLA output from the same CLI you use for detection.",
    outputExample: `{
  "model": "smolvla",
  "task": "vla",
  "timestamp": "2026-12-06T18:00:00.000000+00:00",
  "image": { "width": 640, "height": 480, "source": "frame.jpg" },
  "objects": [],
  "depth_map": null,
  "segmentation_masks": null,
  "vla_action": [[0.012, -0.034, 0.101, 0.0, 0.257, -0.019]],
  "inference_ms": 96.1
}`,
    outputNotes:
      "vla_action is the action tensor from the policy converted to nested lists of floats; its length and meaning depend on the checkpoint's action space. OpenEye passes only the camera image (no language instruction or robot joint state), so treat the output as raw policy output for experimentation rather than ready-to-send motor commands.",
    moreExamples: [
      { label: "Benchmark the policy on your machine", code: "openeye bench smolvla" },
      { label: "Serve it for a robot controller to poll", code: "openeye serve smolvla --port 8000" },
    ],
    useWhen: [
      "You're exploring VLA models and want a quick way to run one on camera frames.",
      "You want VLA output in the same JSON envelope as your detection and depth results.",
      "You have an NVIDIA GPU (it falls back to CPU otherwise).",
    ],
    alternatives: [
      { slug: "yolov8", why: "structured detections an agent or planner can reason about" },
      { slug: "depth-anything", why: "geometry for a classical motion planner" },
    ],
    hardwareNotes:
      "Runs on CPU and NVIDIA CUDA (moved to the GPU automatically when CUDA is available). Apple Silicon isn't enabled for it in the registry.",
    faq: [
      { q: "Can I send a language instruction?", a: "Not through the CLI yet: OpenEye passes the camera image only. For instruction-conditioned control, use LeRobot directly." },
      { q: "Which extra do I install?", a: "openeye-sh[smolvla], which installs LeRobot and PyTorch." },
      { q: "Why is a VLA model in a computer vision CLI?", a: "Robots need both perception and control. Running SmolVLA through the same pull, run and serve commands lets you compare its actions with detection and depth output from the same camera frames, using one JSON format and one server." },
      { q: "Is the output safe to send to motors?", a: "Not as-is. Validate and scale actions for your robot, and keep a safety layer such as openeye watch --safety in the loop." },
    ],
  },
};
