---
title: POST /v1/uploads
---

Direct uploads for images over 4 MB (up to 20 MB). Requests to the hosted API are capped at 4.5 MB, so a large image goes straight to storage first and you pass its `upload_id` to any image endpoint. Free; needs an API key.

> [!note] This endpoint answers 503 until uploads are enabled on the hosted API. Images at a public URL don't need it: `image_url` already accepts up to 20 MB.

### 1. Ask for an upload URL

```bash
curl -X POST https://openeye.sh/v1/uploads \
  -H "Authorization: Bearer oe_your_key_here" \
  -H "Content-Type: application/json" \
  -d '{"content_type": "image/jpeg", "size": 9500000}'
```

```json
{
  "upload_id": "v1-uploads/user_123/6f1c2a7e-....jpg",
  "upload_url": "https://...",
  "method": "PUT",
  "headers": { "content-type": "image/jpeg" },
  "max_bytes": 20971520,
  "expires_at": "2026-12-19T18:00:00.000Z"
}
```

`content_type` must be `image/jpeg` or `image/png`; `size` is optional but must be at most 20 MB when given.

### 2. PUT the bytes

```bash
curl -X PUT "$UPLOAD_URL" -H "Content-Type: image/jpeg" --data-binary @big-photo.jpg
```

The URL is presigned: send no Authorization header.

### 3. Use the upload_id

```bash
curl -X POST https://openeye.sh/v1/detect \
  -H "Authorization: Bearer oe_your_key_here" \
  -H "Content-Type: application/json" \
  -d '{"upload_id": "v1-uploads/user_123/6f1c2a7e-....jpg"}'
```

An `upload_id` works on every image endpoint and in /v1/batch items, only for the account that created it. Uploads are deleted after one day. The official SDKs (`openeye-client` for Python, `@openeye/client` for TypeScript) do all three steps for you when an image is over 4 MB.
