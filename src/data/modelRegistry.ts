import { modelGroups, type Model } from "./modelsData";

/**
 * Models the `openeye` CLI can pull today, mirrored from
 * cli/openeye_ai/models.yaml. Each one gets a landing page at /models/:slug.
 */
export interface RegistryModel {
  /** CLI id, used in `openeye pull <slug>` and the page URL. */
  slug: string;
  name: string;
  task:
    | "detection"
    | "depth"
    | "segmentation"
    | "vla"
    | "pose"
    | "classification"
    | "ocr"
    | "face"
    | "embedding";
  summary: string;
  hfRepo: string;
  sizeMb: number;
  hardware: { cpu: boolean; cuda: boolean; mps: boolean };
  /** pipx extra that installs this model's runtime dependencies. */
  extra: string;
  /** Example `openeye run` invocation for this model. */
  runExample: string;
  /** Search-oriented phrase used in the page title, e.g. "object detection". */
  keyword: string;
}

export const registryModels: RegistryModel[] = [
  {
    slug: "yolov8",
    name: "YOLOv8",
    task: "detection",
    summary: "Real-time object detection with 80 COCO classes.",
    hfRepo: "ultralytics/yolov8",
    sizeMb: 6,
    hardware: { cpu: true, cuda: true, mps: true },
    extra: "yolo",
    runExample: "openeye run yolov8 photo.jpg --pretty",
    keyword: "real-time object detection",
  },
  {
    slug: "yolo26",
    name: "YOLO26",
    task: "detection",
    summary: "Latest YOLO generation with 80 COCO classes, optimized for speed.",
    hfRepo: "Ultralytics/YOLO26",
    sizeMb: 6,
    hardware: { cpu: true, cuda: true, mps: true },
    extra: "yolo",
    runExample: "openeye run yolo26 photo.jpg --pretty",
    keyword: "fast object detection",
  },
  {
    slug: "rfdetr",
    name: "RF-DETR",
    task: "detection",
    summary: "Real-time detection transformer without NMS post-processing.",
    hfRepo: "rfdetr/rfdetr-base",
    sizeMb: 120,
    hardware: { cpu: true, cuda: true, mps: false },
    extra: "rfdetr",
    runExample: "openeye run rfdetr photo.jpg --pretty",
    keyword: "transformer object detection",
  },
  {
    slug: "grounding-dino",
    name: "Grounding DINO",
    task: "detection",
    summary: "Open-vocabulary object detection from text prompts.",
    hfRepo: "IDEA-Research/grounding-dino-tiny",
    sizeMb: 341,
    hardware: { cpu: true, cuda: true, mps: false },
    extra: "grounding",
    runExample: 'openeye run grounding-dino image.jpg --prompt "red cup"',
    keyword: "open-vocabulary object detection",
  },
  {
    slug: "depth-anything",
    name: "Depth Anything V2",
    task: "depth",
    summary: "Monocular depth estimation from a single camera.",
    hfRepo: "depth-anything/Depth-Anything-V2-Small-hf",
    sizeMb: 98,
    hardware: { cpu: true, cuda: true, mps: true },
    extra: "depth",
    runExample: "openeye run depth-anything scene.png --visualize",
    keyword: "monocular depth estimation",
  },
  {
    slug: "sam2",
    name: "SAM 2",
    task: "segmentation",
    summary: "Zero-shot segmentation via Segment Anything 2.",
    hfRepo: "facebook/sam2-hiera-small",
    sizeMb: 150,
    hardware: { cpu: true, cuda: true, mps: true },
    extra: "sam",
    runExample: "openeye run sam2 photo.jpg --pretty",
    keyword: "zero-shot image segmentation",
  },
  {
    slug: "smolvla",
    name: "SmolVLA",
    task: "vla",
    summary: "Vision-language-action model for robotic control.",
    hfRepo: "lerobot/smolvla_base",
    sizeMb: 500,
    hardware: { cpu: true, cuda: true, mps: false },
    extra: "smolvla",
    runExample: "openeye run smolvla frame.jpg --pretty",
    keyword: "vision-language-action for robots",
  },
  {
    slug: "yolo26-pose",
    name: "YOLO26 Pose",
    task: "pose",
    summary: "Human pose estimation: person boxes plus 17 COCO keypoints.",
    hfRepo: "Ultralytics/YOLO26",
    sizeMb: 8,
    hardware: { cpu: true, cuda: true, mps: true },
    extra: "yolo",
    runExample: "openeye run yolo26-pose people.jpg --pretty",
    keyword: "human pose estimation",
  },
  {
    slug: "yolo26-cls",
    name: "YOLO26 Classify",
    task: "classification",
    summary: "Image classification with top-5 labels from 1000 ImageNet classes.",
    hfRepo: "Ultralytics/YOLO26",
    sizeMb: 6,
    hardware: { cpu: true, cuda: true, mps: true },
    extra: "yolo",
    runExample: "openeye run yolo26-cls photo.jpg --pretty",
    keyword: "image classification",
  },
  {
    slug: "rapidocr",
    name: "RapidOCR",
    task: "ocr",
    summary: "Text detection and recognition on ONNX Runtime, returning text with boxes.",
    hfRepo: "SWHL/RapidOCR",
    sizeMb: 32,
    hardware: { cpu: true, cuda: false, mps: false },
    extra: "ocr",
    runExample: "openeye run rapidocr receipt.jpg --pretty",
    keyword: "OCR text recognition",
  },
  {
    slug: "yunet",
    name: "YuNet Face",
    task: "face",
    summary: "Face detection with five landmarks and optional face blurring.",
    hfRepo: "opencv/face_detection_yunet",
    sizeMb: 0.3,
    hardware: { cpu: true, cuda: false, mps: false },
    extra: "face",
    runExample: "openeye run yunet crowd.jpg --prompt blur --visualize",
    keyword: "face detection and blurring",
  },
  {
    slug: "clip",
    name: "CLIP ViT-B/32",
    task: "embedding",
    summary: "Image embeddings for search and zero-shot labels from text.",
    hfRepo: "laion/CLIP-ViT-B-32-laion2B-s34B-b79K",
    sizeMb: 605,
    hardware: { cpu: true, cuda: true, mps: true },
    extra: "embedding",
    runExample: 'openeye run clip photo.jpg --prompt "cat, dog, car"',
    keyword: "image embeddings and zero-shot classification",
  },
  {
    slug: "grounded-sam2",
    name: "Grounded SAM 2",
    task: "segmentation",
    summary: "Open-vocabulary segmentation: a text prompt becomes pixel masks.",
    hfRepo: "facebook/sam2.1-hiera-tiny",
    sizeMb: 845,
    hardware: { cpu: true, cuda: true, mps: false },
    extra: "grounded-sam",
    runExample: 'openeye run grounded-sam2 kitchen.jpg --prompt "mug, laptop" --visualize',
    keyword: "text-prompted image segmentation",
  },
];

export const taskLabels: Record<RegistryModel["task"], string> = {
  detection: "Object detection",
  depth: "Depth estimation",
  segmentation: "Segmentation",
  vla: "Vision-language-action",
  pose: "Pose estimation",
  classification: "Image classification",
  ocr: "OCR",
  face: "Face detection",
  embedding: "Image embeddings",
};

export function getRegistryModel(slug: string): RegistryModel | undefined {
  return registryModels.find((m) => m.slug === slug);
}

/** Catalog entry (creator, long description) for a registry model, if any. */
export function getCatalogModel(name: string): Model | undefined {
  for (const group of modelGroups) {
    const found = group.models.find((m) => m.name === name);
    if (found) return found;
  }
  return undefined;
}

/** Registry slug for a catalog model name, so catalog cards can link to it. */
export function slugForModelName(name: string): string | undefined {
  return registryModels.find((m) => m.name === name)?.slug;
}
