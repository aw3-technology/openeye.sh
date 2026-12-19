---
title: openeye watch
---

Live camera feed with real-time detections displayed in the terminal using Rich.

```bash
openeye watch --models yolov8
openeye watch --models yolov8,depth-anything
openeye watch --models yolov8 --safety
openeye watch --models yolov8 --video demo.mp4
openeye watch --models yolov8 --demo
openeye watch --models yolov8 --track --zone dock:0.1,0.5,0.6,0.5,0.6,1,0.1,1 --events events.jsonl
openeye watch --models yolov8 --line door:0.5,0,0.5,1 --json | jq .
openeye watch --models yolov8 --rules rules.yaml
```

### Options

| Flag | Description |
|------|-------------|
| --models, -m <names> | Comma-separated model names (default: yolov8) |
| --camera, -c <index> | Camera index (default: 0) |
| --video, -v <path> | Video file path (fallback if camera fails) |
| --safety, -s | Enable Safety Guardian with zone-based human detection |
| --danger-m <metres> | Danger zone threshold (default: 0.5, requires --safety) |
| --caution-m <metres> | Caution zone threshold (default: 1.5, requires --safety) |
| --demo | Warm up models before starting for zero cold-start |
| --track | Track objects across frames (ByteTrack) and show track IDs |
| --zone NAME:x1,y1,x2,y2,x3,y3,... | Polygon zone in 0-1 coordinates (repeatable; implies --track) |
| --line NAME:x1,y1,x2,y2 | Counting line in 0-1 coordinates (repeatable; implies --track) |
| --zones-file <yaml> | YAML file with zones and lines (implies --track) |
| --events <file> | Append enter/exit/cross events to this JSONL file |
| --json | Print one JSON object per frame to stdout instead of the live TUI |
| --rules <yaml> | Rules file: trigger webhooks, Slack, MQTT (and more) on detections. Check it first with openeye rules validate / openeye rules test |
| --allow-shell | Allow shell actions in --rules |

### Safety Guardian

With `--safety`, the terminal overlay shows color-coded proximity zones around detected humans:

- **SAFE** (green) — human is beyond caution threshold
- **CAUTION** (yellow) — human within caution zone
- **DANGER** (red) — human within danger zone, halt recommended

```bash
openeye watch --models yolov8 --safety --danger-m 0.5 --caution-m 1.5
```
