/**
 * Docs lookup for the agent. Loaded on first use (dynamic import in tools.ts),
 * so the Markdown never weighs on the dashboard itself.
 */
import { parseFrontmatter } from "@/data/docs-markdown";

const files = import.meta.glob<string>("../data/docs/*.md", { query: "?raw", import: "default", eager: true });

interface Page {
  id: string;
  title: string;
  body: string;
}

const pages: Page[] = Object.entries(files).map(([path, raw]) => {
  const id = path.split("/").pop()!.replace(/\.md$/, "");
  const { title, body } = parseFrontmatter(raw);
  return { id, title: title || id, body: body.trim() };
});

const STOP = new Set("a an and are can do does for how i in is it my of on or the to what when where which with you".split(" "));
const words = (s: string) => s.toLowerCase().match(/[a-z0-9]+/g) ?? [];
const MAX_DOC_CHARS = 12_000;

export function searchDocs(query: string, limit = 5) {
  const terms = [...new Set(words(query))].filter((w) => !STOP.has(w));
  return pages
    .map((page) => {
      const title = `${page.title} ${page.id}`.toLowerCase();
      const body = page.body.toLowerCase();
      let score = 0;
      let first = -1;
      for (const t of terms) {
        if (title.includes(t)) score += 10;
        const hits = body.split(t).length - 1;
        if (!hits) continue;
        // A page that covers every term beats one that repeats a single term.
        score += 4 + Math.min(hits, 6);
        const at = body.indexOf(t);
        if (first < 0 || at < first) first = at;
      }
      const start = Math.max(0, first - 80);
      return { id: page.id, title: page.title, score, excerpt: page.body.slice(start, start + 360).replace(/\s+/g, " ").trim() };
    })
    .filter((r) => r.score > 0)
    .sort((a, b) => b.score - a.score)
    .slice(0, limit)
    .map(({ score: _score, ...r }) => r);
}

export function readDoc(id: string) {
  const page = pages.find((p) => p.id === id);
  if (!page) return null;
  const cut = page.body.length > MAX_DOC_CHARS;
  return { id, title: page.title, url: `/docs/${id}`, body: cut ? `${page.body.slice(0, MAX_DOC_CHARS)}\n[cut: the page is longer]` : page.body };
}
