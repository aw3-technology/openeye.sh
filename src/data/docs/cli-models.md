---
title: Model Management
---

Commands for inspecting, removing, bundling and adding models. See openeye pull and openeye list for downloading and browsing. The same commands are also grouped under openeye models (models info, models list, models pull, models remove).

### openeye models info

Show a model's license, task, classes, size, hardware hints, variants and install state.

```bash
openeye models info yolo26
openeye models info clip --json
```

### openeye pack / openeye unpack

Move models to a machine without internet access. pack bundles downloaded weights, their registry entries and sha256 checksums into a tar; unpack verifies every checksum and installs them, without using the network.

```bash
openeye pack yolov8 depth-anything -o models.tar.gz   # .tar, or .tar.gz to compress
openeye unpack models.tar.gz                           # --force replaces installed models
openeye --offline run yolov8 photo.jpg                 # or OPENEYE_OFFLINE=1
```

pack --no-variants leaves out downloaded variants (int8, fp16, ...).

### openeye remove

Delete downloaded weights from ~/.openeye/models/.

```bash
openeye remove yolov8
```

### openeye add-model

Add a model to the registry.

```bash
openeye add-model my-detector --name "My Detector" --task detection \
  --adapter onnx_generic --hf-repo me/my-detector --filename model.onnx --size-mb 12
```

| Flag | Description |
|------|-------------|
| KEY | Registry key (required) |
| --name <text> | Display name (defaults to the key) |
| --task <task> | detection, depth, segmentation, classification, or embedding |
| --adapter <key or path> | Built-in adapter key (e.g. onnx_generic, tensorrt_generic) or a path to a .py file |
| --hf-repo <id> | Hugging Face repo ID to pull from |
| --filename <name> | Weights filename in that repo |
| --size-mb <n> | Size in MB, shown by openeye list |
| --description <text> | Description |

### openeye register-adapter

Register a custom adapter file and add a registry entry for it in one step.

```bash
openeye register-adapter my-model ./my_adapter.py --name "My Model" --task detection
```

| Flag | Description |
|------|-------------|
| KEY | Registry key (required) |
| ADAPTER_PATH | Path to the adapter .py file (required); it must define a class named Adapter that subclasses ModelAdapter |
| --name <text> | Display name |
| --task <task> | Task type |
| --description <text> | Description |

See Model Adapters for how to write one.

### openeye update-registry

Fetch the latest registry from the OpenEye repository (cli/openeye_ai/models.yaml on main) and save models you don't have yet.

```bash
openeye update-registry
```

add-model, register-adapter, and update-registry write to ~/.openeye/custom_models.yaml, never to the models.yaml inside the package, so the models you add survive upgrades and reinstalls. A key that's already in the registry can't be added again.
