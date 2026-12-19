# Maintenance checkpoint

Daily maintenance log for openeye.sh. Each entry records what was audited, so the next run
starts from "Audited through".

## 2026-12-19

**Audited through: 2026-12-19T20:40Z** (window 2026-12-12T20:40Z → 2026-12-19T20:40Z, first checkpoint)

Inspected
- Viziera (app FgbHmXQrP2H3puWADbgSE): no error groups seen in the window; the only non-resolved group
  (#1947, a third-party `@context` TypeError from 2026-11-13) is already `ignored`.
- Viziera metrics: ~8.7K requests. /api/mcp POST 200 ×6073, 202 ×2350 (MCP notifications), GET 405 ×276
  (stateless Streamable HTTP, expected); /api/v1 GET 200 ×67, 405 ×23, 404 ×10, POST 401 ×18 (no key);
  /api/auth 401 ×9. Web vitals: homepage LCP avg 6.8 s (max 18.6 s, n=16); other pages 0.9–4.7 s.
- Vercel: 0 runtime errors in 7 days; warn logs are only Better Auth "User not found" on email sign-in
  (9 attempts, already addressed 12-10 by the openeye.net note on /login). Prod deploys all READY.
- App DB (Neon, read-only): 24 users, 0 new, 0 sessions created, 0 api_usage_log rows (hosted /v1 unused
  with keys this week), 8 API keys (latest 2026-11-28).

Findings and fixes
- Homepage LCP: the prerendered hero demo block (`#demo`) and the VisionFrame camera image inside it
  started at `opacity:0` and only appeared after the 370 KB JS bundle hydrated, so LCP waited on JS.
  Entrance is now slide/scale only, so the hero image paints from the static HTML.
- Hashed `/assets/*` files were served `max-age=0, must-revalidate`; now
  `public, max-age=31536000, immutable` (single-group header source).
- `.worktrees/` added to .gitignore.

Not inspected
- MCP tool-call outcomes (not logged per call), backend/ fleet control plane (not deployed), PyPI/CLI.

Carried forward
- ~110 below-the-fold elements still prerender at opacity 0 (scroll reveals); fine for LCP but invisible
  without JS. Consider if SEO/no-JS rendering matters.
- Re-check homepage LCP in Viziera after this deploy.
