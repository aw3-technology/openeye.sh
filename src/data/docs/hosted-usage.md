---
title: GET /v1/usage
---

Your credit balance and API usage over the last `days` days (default 30, clamped to 1–365). Free; needs an API key, and isn't rate limited.

```bash
curl "https://openeye.sh/v1/usage?days=7" \
  -H "Authorization: Bearer oe_your_key_here"
```

```json
{
  "balance": 480,
  "credits_remaining": 480,
  "total_requests": 20,
  "total_calls": 20,
  "total_credits_used": 20,
  "credits_used": 20,
  "by_endpoint": { "/v1/detect": 20 },
  "daily_credits": { "2026-11-04": 12, "2026-11-05": 8 },
  "truncated": false,
  "endpoints": {
    "/v1/detect": { "requests": 20, "credits": 20, "errors": 2 }
  },
  "by_api_key": [
    { "api_key_id": "5b0c...", "name": "Production", "key_prefix": "oe_ab12",
      "requests": 15, "credits": 15, "errors": 1,
      "by_endpoint": { "/v1/detect": { "requests": 15, "credits": 15 } } },
    { "api_key_id": "9e41...", "name": "Staging", "key_prefix": "oe_cd34",
      "requests": 5, "credits": 5, "errors": 1,
      "by_endpoint": { "/v1/detect": { "requests": 5, "credits": 5 } } }
  ],
  "current_api_key_id": "5b0c..."
}
```

### Fields

| Field | Meaning |
|-------|---------|
| balance | Current credit balance from Cred; null if the lookup failed (for example, no Cred account yet) |
| credits_remaining | Same as balance (kept for the openeye CLI) |
| total_requests | Successful billed calls in the window |
| total_calls | Same as total_requests (kept for the openeye CLI) |
| total_credits_used | Credits spent in the window |
| credits_used | Same as total_credits_used |
| by_endpoint | Call count per endpoint |
| daily_credits | Credits spent per day (YYYY-MM-DD, database time zone) |
| truncated | Always false today |
| endpoints | Per endpoint: successful `requests`, `credits` spent, and `errors` (calls that got a non-2xx answer) |
| by_api_key | Per API key: `name`, `key_prefix`, `requests`, `credits`, `errors` and a per-endpoint split. `api_key_id` is null for calls made on /mcp with a 1Profile token and for keys you have since deleted (their usage is kept) |
| current_api_key_id | The id of the key that made this request, to find yourself in by_api_key |

Usage covers every API key on your account. The totals count only successful calls, so rejected or failed requests (402, 429, bad images, ...) appear only in the `errors` counts.

### From the CLI

```bash
openeye api usage --days 7
```

The CLI prints credits remaining, credits used, total calls, and calls per endpoint for the window. The dashboard's Settings → Credits page shows the same balance and lets you buy more.
