---
title: JavaScript / TypeScript
---

### Official client: @openeye/client

The repo ships a typed, dependency-free ESM client for every hosted endpoint in `sdk/typescript` (package `@openeye/client`, built on fetch). It isn't on npm yet, so install it from a clone of the repo:

```bash
npm install ./sdk/typescript
```

```typescript
import { readFile } from "node:fs/promises";
import { OpenEye } from "@openeye/client";

const client = new OpenEye({ apiKey: process.env.OPENEYE_API_KEY });

const result = await client.detect({ image: await readFile("photo.jpg"), confidence: 0.3 });
for (const obj of result.objects) console.log(obj.label, obj.confidence);

await client.detect({ imageUrl: "https://example.com/street.jpg", prompt: "red car, dog" });
await client.embed({ imageUrl: "https://example.com/dog.jpg", texts: ["a dog", "a cat"] });
await client.detect({ image: await readFile("photo.jpg"), idempotencyKey: "photo-0001" });
```

Every endpoint has a method (`detect`, `depth`, `describe`, `segment`, `ocr`, `embed`, `batch`, `upload`, `models`, `usage`), and failures throw `OpenEyeError` with the HTTP `status`. See `sdk/typescript/README.md`. Keep the key on a server, as below.

The examples below use plain `fetch`.

### Object Detection (hosted API, Node 18+)

Keep the API key on a server; don't ship it to browsers. The hosted API sends open CORS headers, but a key in browser code is visible to every visitor, so the hosted examples below are for Node.js (18+) or another server-side runtime; browser pages can call a self-hosted `openeye serve` instead.

```typescript
import { readFile } from "node:fs/promises";

const form = new FormData();
form.append("file", new Blob([await readFile("photo.jpg")], { type: "image/jpeg" }), "photo.jpg");
form.append("confidence", "0.3");

const resp = await fetch("https://openeye.sh/v1/detect", {
  method: "POST",
  headers: { Authorization: `Bearer ${process.env.OPENEYE_API_KEY}` },
  body: form,
});
if (!resp.ok) throw new Error(`${resp.status}: ${(await resp.json()).error}`);

const data = await resp.json();
console.log(`${data.objects.length} objects, ${data.credits_used} credit(s)`);
```

### Object Detection (self-hosted, fetch)

```typescript
const form = new FormData();
form.append("file", fileInput.files[0]);

const resp = await fetch("http://localhost:8000/predict", {
  method: "POST",
  body: form,
});

const data = await resp.json();
console.log(`Found ${data.objects.length} objects`);
data.objects.forEach((obj) => {
  console.log(`${obj.label}: ${(obj.confidence * 100).toFixed(1)}%`);
});
```

### Node.js (form-data + node-fetch)

The `form-data` package works with `node-fetch`, not with Node's built-in `fetch` (use the built-in `FormData` with that, as in the hosted example above).

```typescript
import fs from "fs";
import FormData from "form-data";
import fetch from "node-fetch";

const form = new FormData();
form.append("file", fs.createReadStream("photo.jpg"));

const resp = await fetch("http://localhost:8000/predict", {
  method: "POST",
  headers: form.getHeaders(),
  body: form,
});

const data = await resp.json();
console.log(data);
```

### WebSocket (Browser)

```typescript
const ws = new WebSocket("ws://localhost:8000/ws");

ws.onopen = () => {
  console.log("Connected! Send base64-encoded frames.");
};

ws.onmessage = ({ data }) => {
  const msg = JSON.parse(data);
  if (msg.objects) {
    console.log("Detections:", msg.objects);
  }
};
```
