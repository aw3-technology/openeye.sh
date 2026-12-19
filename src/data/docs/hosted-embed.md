---
title: POST /v1/embed
---

Image and text embeddings with CLIP ViT-B/32. Images and texts land in the same 512-dimensional space, so you can search images by text or compare images to each other. Costs 1 credit per input (each image and each text).

> [!note] Embeddings run on OpenEye's GPU host and are available when GET /v1/models lists `clip-vit-b-32` with `"available": true`; until then the endpoint answers 503 and charges nothing.

### Request

Send an image (multipart `file`, JSON `image_url` / `image_base64` / `upload_id`, or a raw JPEG/PNG body), texts, or both. At least one input is required.

| Field | Meaning |
|-------|---------|
| `texts` | Array of strings, up to 32, each up to 1,000 characters (a JSON string in a multipart form) |
| `text` | A single string, same as `texts: [text]` |

```bash
curl -X POST https://openeye.sh/v1/embed \
  -H "Authorization: Bearer oe_your_key_here" \
  -H "Content-Type: application/json" \
  -d '{"image_url": "https://example.com/dog.jpg", "texts": ["a dog", "a cat"]}'
```

That call has three inputs and costs 3 credits.

### Response

```json
{
  "model": "clip-vit-b-32",
  "dimensions": 512,
  "embeddings": [
    { "type": "image", "index": 0, "embedding": [0.0123, -0.0456, "..."] },
    { "type": "text", "index": 0, "embedding": [0.0211, -0.0102, "..."] },
    { "type": "text", "index": 1, "embedding": [-0.0034, 0.0378, "..."] }
  ],
  "inference_ms": 31.2,
  "credits_used": 3
}
```

The image embedding comes first, then the texts in the order you sent them; `index` is the position within its type. Vectors are L2-normalized, so a dot product is the cosine similarity.
