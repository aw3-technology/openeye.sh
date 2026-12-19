# OpenEye API Reference

Five HTTP surfaces exist. Know which one you are talking to:

| Surface | Base URL | Code | Auth |
|---|---|---|---|
| Hosted inference API | `https://openeye.sh/v1` | `api/v1.ts` | `oe_` API key |
| Website server functions | `https://openeye.sh/api/{auth,data,cred}` | `api/auth.ts`, `api/data.ts`, `api/cred.ts` | Better Auth session cookie (same-origin) |
| Local server (`openeye serve`) | `http://localhost:8000` | `cli/openeye_ai/server/` | none by default; `--api-key`/`OPENEYE_SERVER_API_KEY` requires it on all but `/health` (`/v1/*` without a server key: any `oe_` key) |
| Fleet control plane (self-hosted) | `http://localhost:8001` | `backend/src/fleet/` | Better Auth session token, `oe_` key, or device key |
| gRPC perception service | `localhost:50051` | `backend/src/perception_grpc/` | none |

Routing for openeye.sh is in `vercel.json`: `/api/auth/*`, `/api/data/*`, `/api/cred/*`, `/v1/*` and `/api/v1/*` (an alias of `/v1/*`) are rewritten to the functions (the sub-path is passed as `__path` and restored by `restoreRewrittenUrl`); everything else falls back to `index.html`.

---

## Hosted Inference API — `https://openeye.sh/v1` (`api/v1.ts`)

Auth: `Authorization: Bearer oe_...` (preferred); `X-API-Key: oe_...` is accepted only when no `Authorization` header is sent (`api/_lib/api-key-auth.ts`). The key is SHA-256 hashed and looked up in `api_keys.key_hash`; `last_used_at` is updated. Keys are created in Dashboard → Settings → API Keys.

| Method | Path | Credits | Behavior |
|---|---|---|---|
| `GET` | `/v1` | 0 | Public (no key): JSON index of the endpoints below with `methods` and whether each needs `auth` |
| `GET` | `/v1/openapi.json` | 0 | Public OpenAPI 3.1 document built from the route table (`api/_lib/openapi.ts`); also served at `https://openeye.sh/openapi.json`, with `Access-Control-Allow-Origin: *`. Includes `/v1/describe` (omitted only if `OPENROUTER_API_KEY` is unset) |
| `GET` | `/v1/models` | 0 | Public (no key). Array: `yolov8` (available), `qwen2.5-vl` (available: true in production; false only if `OPENROUTER_API_KEY` is unset), `depth-anything-v2` (available: false) |
| `POST` | `/v1/detect` | 1 | image as multipart `file`, JSON `image_url`/`image_base64`, or a raw `image/jpeg`/`image/png` body; `confidence` form/JSON field or query (0-1, default 0.25). YOLOv8n ONNX (COCO-80) on CPU via onnxruntime-web (`api/_lib/yolo.ts`) |
| `POST` | `/v1/describe` | 3 | same image input as `/v1/detect` + `prompt` (default "Describe what you see in this image.", max 2000 chars). OpenRouter, model `OPENROUTER_VLM_MODEL` (default `qwen/qwen2.5-vl-72b-instruct`), max_tokens 512. Returns `{model, description, image:{width,height}, inference_ms, credits_used}`. Live in production; 502 if the upstream model call fails, 503 if `OPENROUTER_API_KEY` is unset |
| `POST` | `/v1/depth` | — | Always 501 on hosted ("Run it with `openeye serve depth-anything`") |
| `GET` | `/v1/usage?days=30` | 0 | `days` clamped to 1-365. Totals count successful (200) calls only |

Routing runs before auth: an unknown path returns 404 and a wrong method returns 405 with an `Allow` header, neither needing a key. `/usage`, `/detect`, `/describe` and `/depth` need a key (401 without one).

Limits: other content types get 415; one image, < 4 MB; `image_url` must be public http(s) (DNS and every redirect hop checked, private addresses refused) (413, Vercel's body cap is 4.5 MB); JPEG or PNG only (415); max 25 megapixels (413 for PNG; an oversized JPEG fails to decode and returns 400). No WebSocket streaming on hosted. `/v1` and `/mcp` send `Access-Control-Allow-Origin: *` and answer `OPTIONS` preflights (auth is header-only, never cookies), so browser MCP clients and Swagger UI work; still keep `oe_` keys out of public web pages — call `/v1` from a server, script or CLI.

Metering (`metered()` in `api/v1.ts`): rate-limit check → Cred deduct (402 if refused; new accounts start with no credits) → run → on failure refund (`refund()` in `api/_lib/credits.ts`) → log to `api_usage_log`. Failed inference calls (4xx/5xx after auth) are logged with `credits_used = 0` and their status code: they count toward the rate limit but are not charged and are excluded from `/v1/usage` totals. Rate limit: `api_keys.rate_limit` (default 60) calls per 60 s, counted from `api_usage_log`; sets `X-RateLimit-Limit`, `X-RateLimit-Remaining`, and `Retry-After` on 429. Credit costs: `CREDIT_COSTS = { detect: 1, depth: 2, describe: 3 }` (`api/_lib/credits.ts`). If `CRED_API_KEY` is unset or `OPENEYE_CREDITS_DISABLED=true`, billing is off (balance reads 0, every call allowed).

Responses:

```jsonc
// POST /v1/detect
{ "model": "yolov8", "objects": [{ "label": "person", "confidence": 0.92, "bbox": { "x": 0.12, "y": 0.08, "w": 0.35, "h": 0.8 } }],
  "image": { "width": 1280, "height": 720 }, "inference_ms": 180.5, "credits_used": 1 }
// POST /v1/describe
{ "model": "qwen/qwen2.5-vl-72b-instruct", "description": "...", "image": { "width": 1280, "height": 720 }, "inference_ms": 2100.4, "credits_used": 3 }
// GET /v1/usage
{ "balance": 847, "credits_remaining": 847, "total_requests": 153, "total_calls": 153,
  "total_credits_used": 180, "credits_used": 180, "by_endpoint": { "/v1/detect": 140 },
  "daily_credits": { "2026-11-04": 22 }, "truncated": false }
```

`bbox` is normalized 0-1 (`x`,`y` top-left, `w`,`h` size). Errors are `{ "error": "<message>" }` with 400, 401, 402, 404 (unknown path), 405 (wrong method, with `Allow`), 413, 415, 429, 501, 502 (upstream VLM failed), 503.

```bash
curl -s https://openeye.sh/v1/detect -H "Authorization: Bearer $OPENEYE_API_KEY" -F file=@photo.jpg -F confidence=0.3
openeye api detect photo.jpg --pretty      # same call from the CLI
```

---

## Website server functions

### `/api/auth/*` — Better Auth (`api/auth.ts`, config `api/_lib/auth.ts`)

- Email/password (min 6 chars), `genericOAuth` provider `1profile` (OIDC, public client with PKCE; "Continue with 1Profile"), Google and Apple only when `GOOGLE_CLIENT_ID/SECRET` / `APPLE_CLIENT_ID/SECRET` are set.
- Account linking across `1profile`, `google`, `apple` on the same email. Ids are UUIDs (`generateId: crypto.randomUUID`).
- Tables `user`, `session`, `account`, `verification` in `db/schema.sql`. `BETTER_AUTH_URL` should be `https://openeye.sh` in production.
- Browser client: `src/lib/auth-client.ts` (`authClient.signIn.email`, `signIn.social({ provider })`, `signUp.email`, `useSession`, `updateUser`, `listAccounts`, `signOut`). App context: `useAuth()` in `src/hooks/useAuth.tsx` (also provides demo mode).

### `/api/data/*` — owner-scoped CRUD (`api/data.ts`, allow-list `api/_lib/resources.ts`)

Every query is filtered by the session user's id (there is no database-level RLS). Only listed columns are writable/filterable; `user_id` is forced server-side; referenced ids (`refs`) must belong to the same user.

```
GET    /api/data/:resource?col=value&ids=a,b&limit=&offset=&count=1   → { data, count? }   (limit max 1000)
POST   /api/data/:resource              body: row          → 201 row
GET    /api/data/:resource/:id                             → row
PATCH  /api/data/:resource/:id          body: partial row  → row
DELETE /api/data/:resource/:id                             → { deleted: 1 }
DELETE /api/data/:resource?col=value    (a filter is required)  → { deleted: n }
POST   /api/data/avatar                 body: image bytes (PNG/JPEG/WebP/GIF, ≤ 2 MB) → { url }  (Vercel Blob)
```

| Resource | Filters | Notes |
|---|---|---|
| `devices` | `status`, `device_type` | POST returns the plaintext `api_key` (`oek_...`) once; only `api_key_hash` is stored and it is never returned |
| `device_resource_history` | `device_id` | |
| `device_commands` | `device_id`, `status` | `command_type` ∈ restart, update_config, deploy_model, rollback_model, ota_update, decommission, collect_logs; queued for the device agent |
| `deployments` | `status` | |
| `deployment_device_status` | `deployment_id`, `device_id` | |
| `device_groups` | — | includes computed `device_count` |
| `group_members` | `group_id`, `device_id` | |
| `maintenance_windows` | `is_active` | |
| `fleet_alerts` | `resolved`, `severity`, `device_id` | no create (written by the control plane); PATCH `resolved`/`resolved_at` only |
| `inference_history` | — | dashboard inference history |
| `observation_memory` | `session_id` | agent-loop observations (`tick`, `detections_json`, `scene_summary`, `change_description`, `significance`, `tags`) |
| `api_keys` | — | client generates the `oe_` key and posts `name`, `key_prefix`, `key_hash`; `key_hash` never returned |

Browser client: `src/lib/api.ts` → `api.list/get/create/update/remove/removeWhere/uploadAvatar`.

### `/api/cred/*` — Cred credits proxy (`api/cred.ts`)

Requires a session. Forwards to `${CRED_API_BASE}/credits-api/<path>` (or `/hosted-checkout` for `checkout`) with the server's `CRED_API_KEY`, forcing `user_id`/`email` in JSON bodies to the session user and injecting identity into `GET balance`. Filters balances to `CRED_CREDIT_TYPE_ID`. Browser client: `src/lib/cred-api.ts` (`credApi.syncUser`, `getBalance`, `createCheckout`, `getPricingTiers`, `getTransactions`; deducting and refunding happen only server-side in `api/_lib/credits.ts`); hooks in `src/hooks/useCredits.ts`.

Referrals (`api/_lib/referrals.ts`): `GET referral` → `{referral_code, settings}` (OpenEye's cred.diy program, amounts never hardcoded); `POST referral/apply {referral_code}` → `{applied, referee_credits?|reason?}`. Both always send `CRED_CREDIT_TYPE_ID` (503 without it, so the project's default program never pays); only accounts under 14 days old with a verified email can apply. `?ref=CODE` is captured on any page (`src/lib/referral.ts`, 30 days) and applied once after sign-in by `DashboardLayout`; the link and copy button live on Settings → Credits (`ReferralCard`).

---

## Local Server — `openeye serve <model>[,<model>...]` (default `127.0.0.1:8000`; `--host 0.0.0.0` for other machines)

Factory `cli/openeye_ai/server/app.py`. CORS (`server/middleware.py`) allows `CORS_ORIGINS` (default `https://openeye.sh`, `https://www.openeye.sh`, `http://localhost:5173`, `:3000`, `:8080`) and answers Chrome Private Network Access preflights, so the hosted dashboard can call `http://localhost:8000`.

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/` | Built-in browser dashboard |
| `GET` | `/health` | Model + status |
| `POST` | `/predict` | multipart `file`, optional `?prompt=`, `?model=` → `PredictionResult` |
| `GET` | `/models`; `POST /models/{name}/load`, `/reload`; `DELETE /models/{name}` | Multi-model serving: lazy load, LRU (`--max-loaded`), hot swap without dropping in-flight requests |
| `POST` | `/jobs`; `GET /jobs`, `/jobs/{id}`; `DELETE /jobs/{id}` | Async jobs (images/videos, uploads or URLs), webhook signed with `--webhook-secret` (`X-OpenEye-Signature: sha256=HMAC(secret, "<ts>.<body>")`) |
| `POST`/`GET` | `/streams`, `/streams/{id}` (`DELETE` stops) | Stream ingest (RTSP/HTTP/HLS/file/camera index, OpenCV, reconnect backoff); results on `WS /ws/streams` |
| `GET` | `/metrics` (`?format=json`), `/metrics/prometheus` | Prometheus metrics |
| `GET` | `/docs`, `/openapi.json` | OpenAPI docs |
| `GET` | `/queue/status` | Inference queue (max 1 concurrent, 16 queued) |
| `GET`/`PUT` | `/config` | Runtime config (PUT: optional `server` section: `models`, `max_loaded`, `max_batch`, `batch_window_ms`); `POST /config/reload` re-reads `--config` (SIGHUP too, not on Windows) |
| `POST` | `/perception` | Full perception frame |
| `POST` | `/vlm/analyze` | VLM analysis (OpenRouter or Nebius keys) |
| `GET` | `/nebius/stats` | Nebius usage |
| `POST` | `/v1/detect`, `/v1/depth`, `/v1/describe`; `GET` `/v1/models`, `/v1/usage` | Hosted-API-compatible routes (key from `Authorization: Bearer` first, then `X-API-Key`; `confidence`/`prompt` from the form field first, then the query string); credits tracked in memory only |
| — | `/agent/start|stop|status|stream|memory|recall|demo/stream` | Agent loop |
| — | `/mlops/*`, `/governance/*` | MLOps and governance routers (governance mounted if importable) |
| `WS` | `/ws` (`?model=`, `?subscribe=streams`), `/ws/streams`, `/ws/perception`, `/ws/agentic`, `/ws/vlm` | Streaming (`?token=<key>` when the server has a key) |
| gRPC | `--grpc-port`: `openeye.v1.Inference` `Predict`, `Health`, `StreamPredict` | `openeye-sh[grpc]`; proto `cli/openeye_ai/server/proto/openeye.proto` |

Inference runs through `server/inference.py` (model routing via `server/models.py`, dynamic batching `--max-batch`/`--batch-window-ms` in `server/queue.py`, which calls `ModelAdapter.predict_batch`).

### PredictionResult (`cli/openeye_ai/schema.py`)

```typescript
interface PredictionResult {
  model: string;
  task: string;
  timestamp: string;
  image: { width: number; height: number; source: string };
  objects: Array<{ label: string; confidence: number; bbox: { x: number; y: number; w: number; h: number } }>; // normalized 0-1
  depth_map?: string | null;          // base64 PNG (depth models)
  segmentation_masks?: Array<{ mask: string; area: number; bbox: BBox; stability_score: number }> | null; // sam2
  vla_action?: number[] | null;       // smolvla
  inference_ms: number;
}
```

---

## Fleet Control Plane — self-hosted (`backend/src/fleet/`, port 8001)

Start: `cd backend/src && DATABASE_URL=... uvicorn fleet.app:create_fleet_app --factory --port 8001`. Uses the same Postgres schema as the website (`db/schema.sql`), so devices registered in the dashboard are visible to it.

Auth (`auth_middleware.py`, `deps.py`): `Authorization: Bearer <Better Auth session token>` (raw token or signed cookie value), `Authorization: Bearer oe_...` / `X-API-Key: oe_...`, and `X-Device-API-Key: oek_...` for device routes. Per-IP rate limit on non-`/v1` routes.

| Prefix | Routes |
|---|---|
| `/devices` | `POST /`, `GET /` (`status`, `device_type`, `tag_key`, `tag_value`), `GET/PATCH/DELETE /{id}`, `PUT /{id}/tags`, `PUT /{id}/config`, `GET /{id}/resources`, `POST /{id}/restart`, `POST /batch` |
| `/heartbeats` | `POST /` (device key; returns pending commands) |
| `/commands` | `GET /` (`device_id`, `status`), `POST /{id}/complete`, `POST /{id}/device-complete` (device key) |
| `/deployments` | `POST /`, `GET /`, `GET /{id}`, `GET /{id}/devices`, `POST /{id}/advance`, `/pause`, `/rollback` |
| `/groups` | `POST /`, `GET /`, `GET/DELETE /{id}`, `POST/GET /{id}/members`, `DELETE /{id}/members/{device_id}`, `PUT /{id}/scaling` |
| `/maintenance` | `POST /`, `GET /` (`active_only`), `GET/PATCH/DELETE /{id}` |
| `/alerts` | `GET /` (`resolved`, `severity`), `POST /{id}/resolve` |
| `/ota` | `POST /update` |
| `/v1` | `POST /detect`, `/depth`, `/describe`; `GET /models`, `/usage`; `WS /v1/stream` (send `{"api_key": "oe_..."}` first; 1 credit per frame). Max image 20 MB. Credits via Cred if `CRED_API_KEY` is set |
| `/health` | `{"status": "ok", "service": "fleet-control-plane"}` |

---

## gRPC Perception Service (port 50051)

`backend/src/perception_grpc/perception_service.py`, service `openeye.PerceptionService`: `GetLatestDetections` (unary), `GetTelemetry` (unary), `StreamDetections` (server-streaming), `StreamTelemetry` (server-streaming).

```json
{ "frame_index": 42, "timestamp": 1710500000.123,
  "detections": [{ "label": "person", "confidence": 0.92, "bbox": { "x1": 0.1, "y1": 0.2, "x2": 0.5, "y2": 0.8 } }],
  "source": "camera_0", "inference_ms": 12.5, "capture_ms": 3.2 }
```

---

## Frontend client libraries (`src/lib/`)

| File | Talks to | Notes |
|---|---|---|
| `api.ts` | `/api/data` | Same-origin session cookie, 15 s timeout |
| `auth-client.ts` | `/api/auth` | Better Auth React client |
| `cred-api.ts` | `/api/cred` | Credits, checkout, transactions |
| `openeye-client.ts` | local `openeye serve` | `health`, `predict`, `getConfig`, `putConfig`, `vlmAnalyze`, `perception`, `nebiusStats`; `get/setStoredServerUrl` (localStorage) |
| `openeye-ws.ts` | local WebSockets | `new OpenEyeWebSocket(url, path = "/ws")`, auto-reconnect (10 attempts, 30 s cap) |
| `fleet-client.ts` | facade | `getFleetClient()` picks `CloudFleetClient` (`fleet-client-cloud.ts`, `/api/data`) on cloud hosts or `LocalFleetClient` (`fleet-client-local.ts`, fleet server URL) locally; interface in `fleet-client-interface.ts` |
| `deployment-env.ts` | — | `isCloudDeployment()`: `openeye.sh`, `www.openeye.sh`, `*.vercel.app`, or `VITE_DEPLOY_ENV=cloud|local` |
| `governance-client.ts`, `mlops-client.ts` | local server | `/governance/*`, `/mlops/*` |

## React hooks (`src/hooks/`)

| File | Hooks |
|---|---|
| `useAuth.tsx` | `useAuth()` → `{ user, loading, isDemo, signOut, signInAsDemo }` |
| `useOpenEyeConnection.tsx` | `useOpenEyeConnection()` — server URL, client, connection state |
| `useOpenEyeQueries.ts` | `useHealth`, `usePredict`, `useInferenceHistory`, `useSaveInference`, `useApiKeys`, `useDevices` |
| `useObservations.ts` | `useObservations`, `useSaveObservation` (`observation_memory`; sample data in demo mode) |
| `useCredits.ts` | `useCreditBalance`, `useDeductCredits`, `useIssueCredits`, `useCreateCheckout`, `usePricingTiers`, `useCreditTransactions`, `useSyncCredUser` |
| `useFleetQueries.ts` | devices, deployments, groups, maintenance, alerts, OTA, `useFleetSummary` (via `getFleetClient()`) |
| `useOpenEyeStream.tsx`, `usePerceptionStream.tsx`, `useAgentStream.ts`, `useVLMStream.ts`, `useVLMChannel.ts` | Live WebSocket streams to the local server |
| `useGovernanceQueries.ts`, `useMLOpsQueries.ts`, `useConfigEditor.ts` | Local server admin |
| `useInference.ts`, `useRecording.ts`, `useReplay.ts`, `usePerceptionMetrics.ts`, `usePerceptionSafety.ts`, `useSafetyDemoState.ts` | Inference/live-view helpers |

## Key types

- `src/types/fleet.ts`: `DeviceStatus` (pending, online, offline, maintenance, error, decommissioned), `DeviceType` (camera, robot, edge_node, gateway, drone), `DeploymentStrategy` (canary, rolling, blue_green, all_at_once), `DeploymentStatus`, `AlertSeverity`, `CommandType` (same 7 values as `COMMAND_TYPES`), `CommandStatus`.
- `src/types/openeye.ts`: `PredictionResult`, `PerformanceMetrics`, `ModelParameters`, `InferenceHistoryRow`, `ApiKeyRow`, `DeviceRow`.
- `src/types/credits.ts`: `CreditBalance`, `PricingTier`, `CheckoutSession`, `CreditTransaction`.
- `src/types/database.ts`: row types for the Neon tables.
