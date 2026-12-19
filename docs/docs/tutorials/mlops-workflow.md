# MLOps Workflow Guide

End-to-end guide for managing the model lifecycle with `openeye mlops` — from uploading a custom model through production deployment, testing, and automated retraining.

## Prerequisites

- OpenEye CLI installed (`pipx install openeye-sh`; add the `cloud` extra for S3/GCS batch jobs)
- A trained model file (ONNX, TorchScript, SafeTensors, or PyTorch format)
- A test image or dataset for validation

All `openeye mlops` state (registry, promotions, tests, runs) is stored locally in YAML files under `~/.openeye/`.

## 1. Upload a Custom Model

Register a custom-trained model into the OpenEye enterprise registry:

```bash
openeye mlops upload ./my_detector.onnx \
  --name "Warehouse Detector v1" \
  --key warehouse-detector \
  --format onnx \
  --task detection \
  --author "ml-team" \
  --description "Detects pallets, forklifts, and workers" \
  --adapter onnx_generic
```

| Flag | Description |
|------|-------------|
| `--name` / `-n` | Human-readable model name |
| `--key` / `-k` | Unique registry key used in all subsequent commands |
| `--format` / `-f` | Weight format: `onnx`, `torchscript`, `safetensors`, or `pytorch` (auto-detected if omitted) |
| `--task` / `-t` | Task type (default: `detection`) |
| `--adapter` | Adapter to use for inference (default: `onnx_generic`) |

Verify the upload:

```bash
openeye mlops registry
```

## 2. Version Tracking

`upload` registers a new model key at version `1.0.0` (uploading to a key that already exists fails). Add later versions with `POST /mlops/models/{key}/versions` on a running `openeye serve`; there is no CLI command for it. List all versions of a model:

```bash
openeye mlops versions warehouse-detector
```

Output shows version IDs, creation timestamps, current stage, and metadata. Use the version string (for example `1.0.0`) in promotion, export, and testing commands.

View the full provenance chain for any version:

```bash
openeye mlops lineage warehouse-detector 1.0.0
```

This displays the dataset, code commit, and hyperparameters recorded for the version, if lineage was recorded for it.

## 3. Stage Promotion

Models progress through stages: **dev** &rarr; **staging** &rarr; **production** &rarr; **archived**.

Promote a version to staging:

```bash
openeye mlops promote --model warehouse-detector --version 1.0.0 \
  --from dev --to staging \
  --requester "ml-team" \
  --reason "Passed offline eval with 96% mAP"
```

The default gates: dev → staging auto-approves when the version's recorded `accuracy > 0.90` (a freshly uploaded version has no metrics, so its request stays pending until approved); staging → production needs an approver. Request the production promotion, then a reviewer approves or rejects it:

```bash
openeye mlops promote --model warehouse-detector --version 1.0.0 \
  --from staging --to production --requester "ml-team"

# Reviewer approves
openeye mlops approve-promotion --model warehouse-detector --version 1.0.0 --approver "lead-eng"

# Or rejects with reason
openeye mlops reject-promotion --model warehouse-detector --version 1.0.0 \
  --approver "lead-eng" \
  --reason "Latency regression on Jetson"
```

## 4. Export for Edge Deployment

Convert a model version to an optimized edge format:

```bash
openeye mlops export warehouse-detector --version 1.0.0 --format tensorrt \
  --output ./deploy/warehouse-detector.trt
```

| Format | Use Case | Target Hardware |
|--------|----------|-----------------|
| `onnx` | Cross-platform, general purpose | CPU, GPU (via ONNX Runtime) |
| `tensorrt` | Low-latency GPU inference | NVIDIA Jetson, T4, A100 |
| `coreml` | On-device Apple inference | iPhone, iPad, Mac (ANE) |

### SafeTensors Models

Models stored in SafeTensors format (`.safetensors`) are fully supported for export. The export pipeline automatically resolves the model architecture using one of two strategies:

1. **Companion file** — if a TorchScript `.pt` file exists alongside the `.safetensors` weights, it is used directly.
2. **Adapter reconstruction** — otherwise, the model's registered adapter loads the architecture and weights together.

No extra flags are needed; the `model_key` from the registry is passed automatically.

```bash
# Works even when the stored file is .safetensors
openeye mlops export warehouse-detector --version 1.0.0 --format onnx
```

### Quantization

The `--quantize` flag applies dynamic INT8 quantization (ONNX format only). This typically reduces model size by ~4x with minimal accuracy impact for detection workloads.

```bash
openeye mlops export warehouse-detector --version 1.0.0 --format onnx --quantize
```

The quantized file is saved alongside the original with an `_int8` suffix.

List all exports:

```bash
openeye mlops exports --model warehouse-detector
```

## 5. Batch Inference on Datasets

Process a directory of images (or a cloud bucket) in bulk:

```bash
openeye mlops batch-create --model warehouse-detector --version 1.0.0 \
  --input ./test-images/ --output ./results/ \
  --batch-size 32 \
  --workers 4 \
  --format jsonl
```

| Flag | Description |
|------|-------------|
| `--model` / `-m` | Model key |
| `--input` / `-i` | Local directory, `s3://`, or `gs://` path |
| `--output` / `-o` | Where to write results (auto-generated if omitted) |
| `--version` / `-v` | Model version (default: `latest`) |
| `--batch-size` | Images per batch (default: 32) |
| `--workers` | Parallel I/O workers (default: 4) |
| `--format` | Output format: `jsonl` or `csv` |

### Cloud Storage (S3 / GCS)

Input can be a local directory, `s3://`, or `gs://` path; results can also be written to `s3://` or `gs://`. Install the `cloud` extra (`boto3`, `google-cloud-storage`) first.

```bash
# Read from S3, write results to S3
openeye mlops batch-create --model warehouse-detector --version 1.0.0 \
  --input s3://my-bucket/images/ --output s3://my-bucket/results/ \
  --workers 8 --format jsonl

# Read from GCS, write results locally
openeye mlops batch-create --model warehouse-detector --version 1.0.0 \
  --input gs://my-bucket/frames/ --output ./local-results/ \
  --format csv
```

**Authentication** — configure credentials before running cloud jobs:

| Backend | Required Setup |
|---------|---------------|
| S3 | `aws configure` or set `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` |
| GCS | `gcloud auth application-default login` or set `GOOGLE_APPLICATION_CREDENTIALS` |

### Output Formats

- **jsonl** — one JSON object per image, includes all detections and metadata. Best for downstream pipelines.
- **csv** — flat tabular output. Best for quick analysis in spreadsheets or pandas.

### Tuning Workers

The `--workers` flag controls I/O parallelism (image download + preprocessing). For local datasets, 4 workers is usually sufficient. For cloud storage with high latency, increase to 8-16.

## 6. A/B Testing

Compare two model versions by splitting traffic between them:

```bash
openeye mlops create-ab-test \
  --model warehouse-detector \
  --champion v1 \
  --challenger v2 \
  --name "v2-accuracy-test" \
  --traffic 70/30 \
  --max-samples 5000
```

This records a test that splits traffic 70% to `v1` (champion) and 30% to `v2` (challenger) and stops after 5,000 samples. `openeye serve` doesn't route requests through A/B tests on its own: your serving code picks a version with `route_request()` and records outcomes with `record_result()` from `openeye_ai.mlops.ab_testing`. Without `--model`, the model key is derived from the champion string (`yolov8-v2` → `yolov8`).

Check results, then graduate the winner:

```bash
openeye mlops ab-tests warehouse-detector
openeye mlops complete-ab-test <test-id>
```

## 7. Shadow Mode

Run a new model version alongside production without affecting users. The shadow model receives the same inputs and its predictions are logged for comparison, but only the production model's output is served. As with A/B tests, the CLI records the deployment; your serving code feeds it by calling `run_shadow_inference()` from `openeye_ai.mlops.shadow_mode`:

```bash
openeye mlops shadow-mode \
  --model warehouse-detector \
  --champion v1 \
  --challenger v2 \
  --sample-rate 0.5 \
  --max-samples 10000
```

| Flag | Description |
|------|-------------|
| `--champion` | Current production version |
| `--challenger` | Candidate version to evaluate |
| `--model` / `-m` | Model key (auto-detected from champion if omitted) |
| `--sample-rate` | Fraction of requests to shadow (default: 1.0) |
| `--max-samples` | Stop after N samples (optional) |

Monitor the shadow deployment:

```bash
openeye mlops shadow-status warehouse-detector
```

## 8. Feedback Loop

When the model makes mistakes, annotate them to build a correction dataset.

### Submit an Annotation

```bash
openeye mlops annotate warehouse-detector 1.0.0 ./misdetected.jpg \
  --label forklift \
  --type misclassification \
  --predicted pallet \
  --annotator "safety-reviewer" \
  --notes "Occluded forklift near dock door"
```

Annotation types: `false_positive`, `false_negative`, `misclassification`, `wrong_bbox`, `low_confidence`.

### Generate a Feedback Batch

Bundle annotations into a correction dataset for retraining:

```bash
openeye mlops feedback-generate warehouse-detector ./feedback-batch/
```

To record whether a single prediction was right, use `feedback`:

```bash
openeye mlops feedback --prediction-id img-0042 --correct false --label forklift \
  --model warehouse-detector --version 1.0.0
```

### Browse Annotations

```bash
# All annotations for a model
openeye mlops annotations --model warehouse-detector

# Filter by type
openeye mlops annotations --model warehouse-detector --label misclassification

# Show only annotations not yet included in a feedback batch
openeye mlops annotations --model warehouse-detector --unfed

# List feedback batches
openeye mlops feedback-batches --model warehouse-detector
```

## 9. Automated Retraining

### Create a Retraining Pipeline

Define a pipeline that links a model, training script, dataset, and optional schedule:

```bash
openeye mlops pipeline-create \
  --name "warehouse-nightly" \
  --model warehouse-detector \
  --script ./train/retrain.py \
  --dataset ./data/warehouse/ \
  --schedule "0 2 * * *"
```

The `--schedule` flag stores a cron expression on the pipeline (here, 2 AM daily). OpenEye doesn't run a scheduler, so call `openeye mlops retrain` from cron or CI to act on it.

### Trigger a Retraining Run

`retrain` runs the pipeline's training script synchronously and prints the run's final status:

```bash
openeye mlops retrain warehouse-nightly --by "ci-bot"
```

### Monitor Pipelines and Runs

```bash
# List pipelines
openeye mlops pipelines
openeye mlops pipelines --model warehouse-detector

# List runs
openeye mlops runs --pipeline warehouse-nightly
openeye mlops runs --model warehouse-detector

# Check a specific run
openeye mlops run-status <run-id>
```

## Closed Loop: Feedback to Promotion

`openeye mlops loop` runs the whole cycle locally: it exports a model's feedback and annotations to a YOLO dataset, trains a candidate, evaluates it against the current model and promotes it only if it improves. `openeye mlops autolabel` bootstraps a dataset from unlabeled images with Grounding DINO (optionally SAM 2):

```bash
openeye mlops loop yolov8 --dry-run                       # plan only
openeye mlops loop yolov8 --epochs 20 --min-improvement 0.01 --install
openeye mlops autolabel ./images --prompt "mug, laptop" --out dataset/ --review
```

See [Feedback loop and auto-labeling](../cli/commands.md#feedback-loop-and-auto-labeling) for every option.

## Putting It All Together

A typical production workflow:

1. **Train** a model offline and **upload** it to the registry
2. **Validate** with batch inference on a held-out dataset
3. **Promote** to staging and run **shadow mode** against production
4. Review shadow results, **approve** and **promote** to production
5. Run an **A/B test** to confirm real-world performance
6. Collect **feedback** from operators on misdetections
7. Bundle feedback and **retrain** on the corrected dataset
8. **Export** the new version for edge deployment
9. Repeat

```
┌─────────┐    ┌──────────┐    ┌─────────┐    ┌────────────┐
│  Train   │───▶│  Upload   │───▶│ Validate │───▶│  Promote   │
└─────────┘    └──────────┘    └─────────┘    │  (staging)  │
                                               └──────┬─────┘
                                                      │
                              ┌────────────┐    ┌─────▼─────┐
                              │  Promote    │◀───│  Shadow /  │
                              │ (production)│    │  A/B Test  │
                              └──────┬──────┘    └───────────┘
                                     │
                    ┌────────────┐    │    ┌───────────┐
                    │  Feedback  │◀───┴───▶│  Export    │
                    │  + Retrain │         │  (edge)   │
                    └────────────┘         └───────────┘
```
