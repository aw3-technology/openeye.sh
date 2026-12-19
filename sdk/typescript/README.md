# @openeye/client

Official TypeScript client for the [OpenEye](https://openeye.sh) hosted vision API
(`https://openeye.sh/v1`): detection (RF-DETR, Apache 2.0, and open-vocabulary), depth, scene description,
SAM 2 segmentation, OCR, CLIP embeddings, batches, uploads up to 20 MB, and usage. ESM, typed, zero
dependencies; runs on Node 18+, Deno, Bun, edge runtimes and browsers (it uses `fetch`).

## Install

Not on npm yet. Build it from a checkout of the repo:

```bash
cd sdk/typescript && npm run build     # then: npm install /path/to/sdk/typescript
# later: npm install @openeye/client
```

## Use

```ts
import { OpenEye } from "@openeye/client";
import { readFile } from "node:fs/promises";

const client = new OpenEye();              // apiKey defaults to process.env.OPENEYE_API_KEY
// new OpenEye({ apiKey: "oe_...", baseUrl: "http://localhost:8000", timeoutMs: 60_000, maxRetries: 2, fetch })

const image = await readFile("street.jpg"); // Uint8Array, ArrayBuffer or Blob

// Detection (1 credit). model: rfdetr-nano (default), rfdetr-small, rfdetr-medium, rfdetr-base
const det = await client.detect({ image, confidence: 0.3, model: "rfdetr-small" });
det.objects.forEach((o) => console.log(o.label, o.confidence, o.bbox)); // bbox normalized 0-1

// Open-vocabulary detection (3 credits)
await client.detect({ imageUrl: "https://example.com/a.jpg", prompt: "red car, traffic cone" });

// Depth (2 credits): base64 PNG (brighter = closer) + stats
const depth = await client.depth({ image });
console.log(depth.stats.median, depth.depth_map_width, depth.depth_map_height);

// Description / visual Q&A (3 credits)
(await client.describe({ image, prompt: "Is the door open?" })).description;

// SAM 2 segmentation (4 credits): boxes / points normalized 0-1, or neither to segment everything
const seg = await client.segment({ image, boxes: [det.objects[0].bbox] });
await client.segment({ image, points: [{ x: 0.5, y: 0.5, label: 1 }] });

// OCR (2 credits)
const ocr = await client.ocr({ image });
console.log(ocr.text, ocr.lines);

// CLIP embeddings (1 credit per input)
const emb = await client.embed({ image, texts: ["a cat", "a dog"] });

// Batch: up to 32 images, 20% cheaper, per-item results
const batch = await client.batch("detect", ["https://example.com/1.jpg", image, { upload_id: "...", confidence: 0.6 }], {
  options: { confidence: 0.3 },
});
for (const r of batch.results) console.log(r.index, r.ok ? r.result.objects : r.error);

// Uploads (free). Images of 4 MB or more passed as `image` are uploaded automatically.
const uploadId = await client.upload(image);
await client.ocr({ uploadId });

await client.models();       // catalog, no key needed
await client.usage(7);       // balance + usage by endpoint and by API key
```

Each image call takes exactly one of `image`, `imageUrl` (public URL, fetched by the server, up to
20 MB) or `uploadId`. Options are camelCase in the SDK and sent as the API's snake_case fields;
responses are returned as the API's JSON, typed (see `src/types.ts`).

## Errors

Non-2xx answers reject with `OpenEyeError` (`status`, `message`, `body`, `headers`) or a subclass:
`BadRequestError` (400/413/415/422), `AuthenticationError` (401), `InsufficientCreditsError` (402),
`ConflictError` (409), `RateLimitError` (429, `retryAfter`), `NotAvailableError` (501/503),
`ServerError` (5xx), `ConnectionError` (no answer, status 0).

## Idempotency and retries

Pass `idempotencyKey` on any paid call; the server replays the stored response for 24 hours instead
of charging again:

```ts
await client.detect({ image, idempotencyKey: crypto.randomUUID() });
```

The client retries 429, 502, 503, 504 and network errors (exponential backoff, honoring
`Retry-After`) only for GETs and keyed POSTs, so a retry can't double-charge you.

## Development

```bash
cd sdk/typescript
npx vitest run --config vitest.config.ts   # tests use an injected fake fetch; no network
npx tsc -p tsconfig.json --noEmit
```
