// Fingerprint of everything that shapes the plan and deck PDFs.
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";

/** @type {string[]} */
const DIRS = ["src/data/plan", "src/components/plan", "src/pages/pitch"];
const FILES = ["src/pages/BusinessPlan.tsx"];

export function contentHash(root) {
  const files = [
    ...DIRS.flatMap((d) =>
      fs.readdirSync(path.join(root, d), { withFileTypes: true }).filter((e) => e.isFile()).map((e) => `${d}/${e.name}`),
    ),
    ...FILES,
  ].sort();
  const hash = createHash("sha256");
  for (const f of files) hash.update(f).update(fs.readFileSync(path.join(root, f), "utf8").replace(/\r\n/g, "\n"));
  return hash.digest("hex");
}
