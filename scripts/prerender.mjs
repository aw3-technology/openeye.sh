// Build-time prerender: turns the client-only Vite build into static HTML per
// public route so crawlers (Google, Bing, GPTBot, ClaudeBot, PerplexityBot) and
// link unfurlers see real content and per-page meta without running JS.
//
// Runs after `vite build` (client → dist/) and `vite build --ssr` (→ dist-ssr/).
// Writes:
//   dist/<route>/index.html   prerendered public pages
//   dist/404.html             served by Vercel with a real 404 status
//   dist/app.html             unrendered SPA shell for /dashboard (noindex)
//   dist/sitemap.xml, dist/llms.txt, dist/llms-full.txt
//   dist/docs/<slug>.md       raw markdown for each docs page
//   dist/.well-known/mcp/server.json, server-card.json, dist/SKILL.md   agent discovery
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const dist = path.join(root, "dist");
const SITE = "https://openeye.sh";

// Browser globals some providers read during render. Effects never run in
// renderToString, so these only need to satisfy synchronous reads.
const memoryStorage = new Map();
globalThis.localStorage = {
  getItem: (k) => (memoryStorage.has(k) ? memoryStorage.get(k) : null),
  setItem: (k, v) => memoryStorage.set(k, String(v)),
  removeItem: (k) => memoryStorage.delete(k),
  clear: () => memoryStorage.clear(),
};
globalThis.sessionStorage = globalThis.localStorage;

const { render, blogPosts, docEntries, docDescription, registryModels, landingPages, inlineToPlainText } = await import(
  pathToFileURL(path.join(root, "dist-ssr", "entry-server.js")).href
);

const template = fs.readFileSync(path.join(dist, "index.html"), "utf8");
const HEAD_RE = /<!--page-head-->[\s\S]*?<!--\/page-head-->/;
if (!HEAD_RE.test(template) || !template.includes("<!--app-html-->")) {
  throw new Error("index.html is missing the <!--page-head--> / <!--app-html--> markers");
}

// Indexable pages, in sitemap order. `priority`/`changefreq` feed sitemap.xml.
const pages = [
  { path: "/", priority: "1.0", changefreq: "weekly" },
  { path: "/docs", priority: "0.9", changefreq: "weekly" },
  { path: "/models", priority: "0.8", changefreq: "weekly" },
  { path: "/pricing", priority: "0.8", changefreq: "monthly" },
  { path: "/blog", priority: "0.8", changefreq: "weekly" },
  { path: "/use-cases", priority: "0.7", changefreq: "monthly" },
  { path: "/architecture", priority: "0.7", changefreq: "monthly" },
  { path: "/about", priority: "0.7", changefreq: "monthly" },
  { path: "/changelog", priority: "0.6", changefreq: "weekly" },
  { path: "/community", priority: "0.6", changefreq: "monthly" },
  { path: "/demo", priority: "0.6", changefreq: "monthly" },
  { path: "/contact", priority: "0.5", changefreq: "yearly" },
  ...landingPages.map((p) => ({ path: `/${p.slug}`, priority: "0.8", changefreq: "monthly" })),
  ...docEntries.map((d) => ({ path: `/docs/${d.id}`, priority: "0.7", changefreq: "monthly" })),
  ...registryModels.map((m) => ({ path: `/models/${m.slug}`, priority: "0.7", changefreq: "monthly" })),
  ...blogPosts.map((p) => ({ path: `/blog/${p.slug}`, priority: "0.6", changefreq: "yearly", lastmod: p.date })),
  { path: "/terms", priority: "0.3", changefreq: "yearly" },
  { path: "/privacy", priority: "0.3", changefreq: "yearly" },
];
// Prerendered for crawlers/unfurlers but kept out of the sitemap.
const unlisted = ["/login", "/reset-password", "/presentation", "/pitch-deck", "/business-plan", "/hackathon"];

function page(url) {
  const { html, head } = render(url);
  return template.replace(HEAD_RE, head).replace("<!--app-html-->", html);
}

function write(rel, contents) {
  const file = path.join(dist, rel);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, contents);
}

// SPA shell first, before index.html is overwritten by the homepage render.
write(
  "app.html",
  template
    .replace(HEAD_RE, '<title>OpenEye</title>\n    <meta name="robots" content="noindex" />')
    .replace("<!--app-html-->", ""),
);

for (const { path: url } of pages) {
  write(url === "/" ? "index.html" : `${url.slice(1)}/index.html`, page(url));
}
for (const url of unlisted) write(`${url.slice(1)}/index.html`, page(url));
write("404.html", page("/404"));

// sitemap.xml
const today = new Date().toISOString().slice(0, 10);
const sitemap = `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${pages
  .map(
    (p) =>
      `  <url><loc>${SITE}${p.path}</loc><lastmod>${p.lastmod ?? today}</lastmod><changefreq>${p.changefreq}</changefreq><priority>${p.priority}</priority></url>`,
  )
  .join("\n")}
</urlset>
`;
write("sitemap.xml", sitemap);

// Raw docs markdown, linked from llms.txt so agents can fetch clean text.
const docsSrc = path.join(root, "src", "data", "docs");
const docMarkdown = new Map();
for (const d of docEntries) {
  const raw = fs.readFileSync(path.join(docsSrc, `${d.id}.md`), "utf8");
  const body = raw.replace(/^---\n[\s\S]*?\n---\n/, "").trim();
  const md = `# ${d.title}\n\nSource: ${SITE}/docs/${d.id}\n\n${body}\n`;
  docMarkdown.set(d.id, md);
  write(`docs/${d.id}.md`, md);
}

// Agent discovery: MCP directories probe /.well-known/mcp/server.json and
// /SKILL.md daily. Serve the registry manifest and the agent skill as-is.
write(".well-known/mcp/server.json", fs.readFileSync(path.join(root, "server.json")));
// Server card (MCP SEP-1649 draft), probed by agent directories (AgentTrustBot,
// 2026-11-24) before they connect. Tools are listed live by tools/list.
const registry = JSON.parse(fs.readFileSync(path.join(root, "server.json"), "utf8"));
write(
  ".well-known/mcp/server-card.json",
  JSON.stringify(
    {
      serverInfo: { name: "openeye", title: "OpenEye", version: registry.version },
      description: "Hosted OpenEye vision tools: object detection, scene description, depth, segmentation, OCR and CLIP embeddings for an image URL or base64 image.",
      websiteUrl: SITE,
      documentationUrl: `${SITE}/docs`,
      transport: { type: "streamable-http", url: `${SITE}/mcp` },
      // Same list as PROTOCOL_VERSIONS in api/mcp.ts.
      protocolVersions: ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"],
      capabilities: { tools: {} },
      authentication: {
        required: false,
        schemes: ["bearer"],
        description: `openeye_api_models needs no key; other tools take Authorization: Bearer oe_... from ${SITE}/dashboard/settings/api-keys.`,
      },
      tools: "dynamic",
    },
    null,
    2,
  ) + "\n",
);
write("SKILL.md", fs.readFileSync(path.join(root, "openclaw-skill", "openeye", "SKILL.md")));

// llms.txt — https://llmstxt.org
const groups = [...new Set(docEntries.map((d) => d.group))];
const llms = `# OpenEye

> The OpenEye CLI (openeye-sh) is an open-source computer vision CLI and MCP server: it runs YOLO, SAM 2, Depth Anything, Grounding DINO, OCR and CLIP locally and exposes them to AI agents over MCP and a REST API. Install with \`pipx install openeye-sh\`. (Not affiliated with OpenEye security cameras at openeye.net.)

OpenEye runs vision models (YOLOv8, YOLO26 detect/pose/classify, RF-DETR, Grounding DINO, Grounded SAM 2, SAM 2, Depth Anything V2, RapidOCR, YuNet faces, CLIP, SmolVLA) locally on CPU, NVIDIA CUDA, or Apple Silicon, plus your own weights (\`openeye pull ./best.pt --as mymodel\`). \`openeye pull <model>\` downloads weights, \`openeye run <model> <image|dir|video|url>\` prints JSON (or COCO/YOLO/VOC/CSV with \`--format\`), \`openeye watch\` tracks a live camera, and \`openeye serve <model>\` exposes REST, WebSocket and optional gRPC APIs on 127.0.0.1:8000. Source at https://github.com/aw3-technology/openeye.sh. Full docs as one file: ${SITE}/llms-full.txt

- Hosted API: \`https://openeye.sh/v1\` with \`Authorization: Bearer oe_...\` (keys at ${SITE}/dashboard/settings/api-keys). \`GET /v1\` (endpoint index), \`GET /v1/models\` and the OpenAPI 3.1 spec at ${SITE}/openapi.json are public; \`POST /v1/detect\` (RF-DETR Nano, Apache 2.0, 1 credit; image as multipart field \`file\`, JSON \`image_url\`/\`image_base64\`, or a raw image/jpeg or image/png body), \`POST /v1/describe\` (Qwen2.5-VL scene description, 3 credits; same image input plus an optional \`prompt\`), and, when \`GET /v1/models\` lists them available (else 503, no charge), \`POST /v1/depth\` (2), \`/v1/segment\` (SAM 2, 4), \`/v1/ocr\` (2), \`/v1/embed\` (CLIP, 1 per input), and \`POST /v1/detect\` with \`model\` (larger RF-DETR sizes) or \`prompt\` (open-vocabulary OWLv2, 3); \`POST /v1/batch\` (up to 32 images, 20% off), \`POST /v1/uploads\` (presigned upload for images over 4 MB; \`image_url\` takes up to 20 MB), an \`Idempotency-Key\` header for charge-once retries, and \`GET /v1/usage\` (per key and per endpoint) need a key; streaming is self-hosted only. Official clients (not yet published): \`sdk/python\` (openeye-client) and \`sdk/typescript\` (@openeye/client). CORS is open, but keep keys out of browser code: call it from a server, CLI or agent. CLI: \`openeye api detect <image>\` with \`OPENEYE_API_KEY\`.
- Remote MCP server: \`https://openeye.sh/mcp\` (Streamable HTTP, header \`Authorization: Bearer oe_...\`) with the hosted tools openeye_api_detect, openeye_api_describe, openeye_api_depth, openeye_api_segment, openeye_api_ocr, openeye_api_embed (each listed once its model is available), openeye_api_models (no key needed) and openeye_api_usage; images go in as \`image_url\` or \`image_base64\`. Claude Code: \`claude mcp add --transport http openeye https://openeye.sh/mcp --header "Authorization: Bearer oe_..."\`.
- Local MCP server: \`openeye-mcp\` (run \`uvx --from "openeye-sh[mcp]" openeye-mcp\`, or \`pipx install "openeye-sh[mcp]"\`; manifest at ${SITE}/.well-known/mcp.json) exposes 22 tools: local ones (openeye_list, openeye_pull, openeye_run, openeye_serve, openeye_servers, openeye_stop, openeye_health, openeye_bench, openeye_remove, openeye_nebius_stats, openeye_screenshot_detect, openeye_camera_snapshot, openeye_recall, openeye_memory_stats; images in as image_path, image_url or image_base64, annotate=true returns a PNG) and the eight hosted tools (openeye_api_detect, openeye_api_describe, openeye_api_depth, openeye_api_segment, openeye_api_ocr, openeye_api_embed, openeye_api_models, openeye_api_usage; all but models need \`OPENEYE_API_KEY\`).
- Dashboard: ${SITE}/dashboard for API keys, credits, inference history, fleet management and observation memory; connect it to a local \`openeye serve\` at http://localhost:8000 for live inference (the Server dialog takes the server's \`--api-key\` if you set one).

${groups
  .map(
    (g) =>
      `## ${g}\n\n${docEntries
        .filter((d) => d.group === g)
        .map((d) => `- [${d.title}](${SITE}/docs/${d.id}.md): ${docDescription(d)}`)
        .join("\n")}`,
  )
  .join("\n\n")}

## Guides

${landingPages.map((p) => `- [${p.h1}](${SITE}/${p.slug}): ${inlineToPlainText(p.answer)}`).join("\n")}

## Models

${registryModels.map((m) => `- [${m.name}](${SITE}/models/${m.slug}): ${m.summary} \`openeye pull ${m.slug}\``).join("\n")}

## Blog

${blogPosts.map((p) => `- [${p.title}](${SITE}/blog/${p.slug}): ${p.excerpt}`).join("\n")}

## Optional

- [Pricing](${SITE}/pricing): Free open-source CLI and self-hosting; the hosted API is pay per call with credits.
- [Architecture](${SITE}/architecture): System design, inference pipeline, and fleet management.
- [Use Cases](${SITE}/use-cases): Robotics, industrial safety, drone navigation, and home automation.
- [Changelog](${SITE}/changelog): Version history and release notes.
- [About](${SITE}/about): Mission, team, and project history.
`;
write("llms.txt", llms);
write(
  "llms-full.txt",
  `# OpenEye documentation\n\n> Every page of ${SITE}/docs in one file.\n\n${[...docMarkdown.values()].join("\n---\n\n")}`,
);

console.log(
  `prerender: ${pages.length + unlisted.length} pages, 404.html, app.html, sitemap (${pages.length} urls), llms.txt, ${docMarkdown.size} docs .md`,
);
