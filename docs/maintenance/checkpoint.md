# Maintenance checkpoint

Daily maintenance log for openeye.sh. Each entry records what was audited, so the next run
starts from "Audited through".

## 2026-12-22

**Audited through: 2026-12-22T16:45Z** (window 2026-12-21T17:00Z → 2026-12-22T16:45Z, overlapping the last entry)

Inspected
- Vercel production, complete (no more pages): runtime logs 1, requests ≥400 176, function invocations 1,375. 0 5xx.
  The one log line is "[api/cred] slow upstream: POST checkout took 3605 ms" (12-21 18:16Z, the packs check below).
- Neon (read-only): 24 users, 0 new users, sessions or keys. One api_usage_log row: /agent at 12-21 17:15:49Z
  (the previous run's own test).
- Signed-in traffic: only the 12-21 follow-up that created the OpenEye credit packs and checked checkout up to Stripe
  (17:15–18:16Z). No other dashboard or agent use.
- Viziera: no error groups in the window. LCP 13 samples, avg 1.6 s (/login 1.1 s); one 6.2 s on a docs page.
- CI: nightly 09:24Z green, every push green. Claude Code transcripts: no OpenEye MCP use outside this session.

Findings and fixes
- ROS 2 bridge (#71, reported by a contributor): float-second stamps lost nanoseconds (1700000000 s + 123456789 ns
  came back as …716 ns). `process_detections()` now also takes `(sec, nanosec)`, a dict or a
  `builtin_interfaces/Time` and keeps them exact. PR #91, merged as 75d0e66.
- Dependabot alert #55 (high): transformers < 5.25.0 `serve` model-pin bypass. The CLI lock now pins 5.27.1
  (9db7253), locked with the repo's uv. Dependabot's #92 was closed: its newer lock format rewrote platform markers
  across unrelated packages. CLI tests: 1313 passed with the depth and embedding extras.
- Deployed: dpl_Bo6XaPuTGn4kp5XLwADSCFAeDhVJ (9db7253). smoke-hosted 9/9, no runtime errors or 5xx after.

Seen, no action
- Dependabot alert #56 (medium): Pillow ImageMath division crash, no fixed version yet. OpenEye never imports ImageMath.
- Probes: /.well-known/agent-card.json, agent.json, oauth-protected-resource (the MCP server has no auth, so 404 is
  right), /api/pricing, /subprocessors. codex_cli tried POST /v1/chat/completions (not an OpenAI-compatible API).
- GET /v1/describe from browsers answers 405 "Use POST", which is already clear.

Not inspected / gaps
- Cred's own logs. MCP tool-call outcomes (not logged per call). backend/ (not deployed).

Carried forward
- Issue #71: assigning jonathan0626 failed ("not found"); the reply on the issue says it's theirs.
- Confirm alert #55 closes after GitHub rescans the lock.

## 2026-12-21

**Audited through: 2026-12-21T17:15Z** (window 2026-12-20T21:00Z → 2026-12-21T17:15Z, overlapping the last entry)

Inspected
- Vercel production, complete (no more pages): runtime logs 10, requests ≥400 256, function invocations 1,409. One 5xx (below).
- Neon (read-only): 24 users, 0 new users, sessions or keys; 6 api_usage_log rows, all /agent at 23:28–23:31Z on 12-20
  (the previous run's own agent test).
- Viziera: no new error groups. Homepage LCP since the 12-19 fix: 1.7–3.5 s, plus one 14.4 s outlier (was 6.8 s average).
- The 12-20 commits, all live on 0efce70. CI green, including the nightly run at 09:26Z. npm audit: 0.
- Agent attachments, tested in production on a real account: PNG, PDF and text files were each read correctly.

Findings and fixes
- An empty file could be attached. Empty data is how the browser marks a file it no longer resends, so the agent answered
  that its contents "are no longer shown in this chat". The panel now refuses it with "<name> is empty.".
- GET /api/cred/transactions answered 500 once (2026-12-20T23:29:03Z, during the previous run's testing; the calls
  around it were 200). It was Cred's status passed through, and nothing was logged, so the cause is unknown. The proxy
  now logs Cred 5xx answers.

Not inspected / gaps
- Cred's own logs. MCP tool-call outcomes (not logged per call). backend/ (not deployed).

Seen, no action
- One Windows visitor failed email sign-in 7 times ("User not found", 13:16–13:20Z on 12-21), then started 1Profile and
  did not come back: the known openeye.net camera-customer mix-up, already explained on /login.
- Cold signed-in requests take 1.1–1.9 s (function start plus loading Better Auth); Cred's balance adds about 1 s.
- 404/405/401s are crawlers and directory probes.

Carried forward
- Cred still has no OpenEye credit packs (prices are the owner's call).

## 2026-12-20

**Audited through: 2026-12-20T21:42Z** (window 2026-12-19T20:40Z → 2026-12-20T21:42Z)

Inspected
- Vercel production (all pages, nothing left out): runtime logs 5, requests ≥400 641, function invocations 1,736.
  0 5xx. 0 runtime errors after 22:22Z on 12-19.
- Neon (read-only): 0 new users, 2 sessions, 0 new keys. api_usage_log had 0 rows in the window, even though a paid call was made (see below).
- Viziera: one new group (#5910, 1Profile `account_not_linked` ×3, 12-19 22:09–22:10Z). It happened before
  546883e deployed and has not recurred, so it is now marked resolved. Google and Apple got the same fix in cb12fd8.
- Dashboard agent: no real conversations yet. The only /api/agent calls were our own curl checks during deploys
  (404 before the route existed, 401 without a session). Nothing to evaluate.

Findings and fixes (a665a41, deployed dpl_9BcLgsRczeBbJSvahDRQrXAQnGyY, smoke 9/9, CI green)
- Data integrity: `api_usage_log.api_key_id` was ON DELETE CASCADE, so deleting a key erased its usage.
  A paid /v1/detect at 12-19 23:40:30Z used a key that was deleted at 23:40:39Z, and its row disappeared.
  The column is now ON DELETE SET NULL: migrated in prod and in db/schema.sql, with a regression test.
- Fleet Overview cards overflowed when the agent panel was open. They now use auto-fit grids, and MetricCard
  keeps its icon. The Models pages no longer repeat the sidebar's links as tabs.
- ChatWidget's teardown poll threw "document is not defined" after a test's DOM was torn down. ESLint now
  skips `.worktrees/`, `dist-ssr/`.
- `/assets/docs/:slug.md` (224 crawler 404s) now 308s to `/docs/:slug.md`.

Not inspected / gaps
- The cold-start "[auth] slow init" (1Profile warm-up 1.7–1.9 s) is still there for signed-in requests on a fresh instance.
- Local DashboardSidebar tests took 2–4 s each and timed out at load average ~300 (other sessions). They pass
  in CI and when the machine is idle.

Follow-up the same day (128db45 → 4b4a5c4, all deployed, smoke 9/9)
- The rail's "Agent" section is now "Autonomy". The Settings pages also lost their tabs that repeated the sidebar.
- Signed-in requests no longer wait for 1Profile discovery. getSessionAuth() is Better Auth without the 1Profile
  provider, used by requireUser and by get-session with a cookie. Cold signed-in get-session: ~2 s → 0.4 s.
- Agent tested on a real account (Claude in Chrome). get_credits crashed because Cred /transactions answers
  `{ transactions, limit, offset }`, not `{ data, count }`. The proxy also passed every AW3 app's rows (Scrappy,
  QuickTube, Kavanah, Electrum). It now filters to OpenEye's credit type and answers `{ data, has_more }`. The prompt
  now explains Electrum.
- The agent-button pill showed colored slivers at both ends. Its gradient is now sized to the border box.
- MCP registry: 0.4.0 is already the latest there. Glama: the server listing is already verified for aw3-technology;
  there is no openeye.sh connector listing to claim. Both closed.

Carried forward
- Cred has NO OpenEye credit packs, so nobody can buy credits. The page now says so. Creating packs (prices) is the
  user's call.
- Re-check homepage LCP in Viziera.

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
