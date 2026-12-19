// Prints /business-plan and /pitch-deck to public/downloads/*.pdf with the
// locally installed Chrome, from a finished `npm run build`.
//   npm run build && npm run pdf
// Run it after any change to src/data/plan, src/pages/pitch or their styles;
// src/data/plan/__tests__/plan.test.ts fails while the PDFs are out of date.
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";
import { contentHash } from "./plan-hash.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const dist = path.join(root, "dist");
const out = path.join(root, "public", "downloads");
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml", ".woff2": "font/woff2" };

const server = http.createServer((req, res) => {
  const p = path.join(dist, path.normalize(decodeURIComponent(new URL(req.url, "http://x").pathname)));
  const file = [p, path.join(p, "index.html")].find((f) => f.startsWith(dist) && fs.existsSync(f) && fs.statSync(f).isFile());
  if (!file) return res.writeHead(404).end();
  res.writeHead(200, { "Content-Type": TYPES[path.extname(file)] ?? "application/octet-stream" });
  fs.createReadStream(file).pipe(res);
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${server.address().port}`;

const browser = await chromium.launch({ channel: "chrome" });
try {
  fs.mkdirSync(out, { recursive: true });
  const page = await browser.newPage();
  // Analytics and API calls have no place in a print run.
  await page.route(/viziera\.ai|\/api\//, (r) => r.abort());
  const footer = (text) =>
    `<div style="width:100%;padding:0 0.85in;font:8px Helvetica,Arial,sans-serif;color:#666;display:flex;justify-content:space-between"><span>${text}</span><span class="pageNumber"></span></div>`;
  for (const [route, name, options] of [
    ["/business-plan", "openeye-business-plan", { displayHeaderFooter: true, headerTemplate: "<span></span>", footerTemplate: footer("OpenEye business plan, openeye.sh/business-plan") }],
    ["/pitch-deck", "openeye-pitch-deck", {}],
  ]) {
    await page.goto(base + route, { waitUntil: "networkidle" });
    await page.evaluate(() => document.fonts.ready);
    await page.pdf({ path: path.join(out, `${name}.pdf`), preferCSSPageSize: true, printBackground: true, tagged: true, outline: true, ...options });
    console.log(`public/downloads/${name}.pdf`);
  }
  fs.writeFileSync(path.join(out, "content-hash.txt"), contentHash(root) + "\n");
} finally {
  await browser.close();
  server.close();
}
