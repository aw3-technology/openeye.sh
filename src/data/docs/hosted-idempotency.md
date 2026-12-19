---
title: Idempotency-Key
---

Retry a billed call safely. Send an `Idempotency-Key` header on any billed POST (detect, depth, describe, segment, ocr, embed, batch) and a retry with the same key replays the first response instead of running and charging again.

```bash
curl -X POST https://openeye.sh/v1/detect \
  -H "Authorization: Bearer oe_your_key_here" \
  -H "Idempotency-Key: 4d6c1f0e-photo-0001" \
  -F "file=@photo.jpg"
```

### Rules

- The key is 1–255 visible ASCII characters; a UUID per logical request works well.
- Keys are remembered for 24 hours, per API key.
- Same key and same request: the stored response is returned with the same status and body, no credits are charged, and the response carries `Idempotent-Replayed: true`.
- Same key, different request (another image or other options): 422.
- Same key while the first call is still running: 409. Wait and retry.
- Only successful responses are stored. If the first call failed, retrying with the same key runs it again.

> [!note] If idempotency isn't enabled on the server yet, a request that sends the header gets 501 rather than being run without protection. Drop the header to call the endpoint normally.

The official SDKs (`openeye-client`, `@openeye/client`) send the header when you pass `idempotency_key` / `idempotencyKey`, and only retry billed calls automatically when a key is set.
