import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { contentHash } from "../../../../scripts/plan-hash.mjs";
import { deckSources } from "@/pages/pitch/slides";
import { citedSources } from "../citations";
import { edgeSoftware2026, visionMarket2026 } from "../facts";
import { byYear, runScenario, scenarios, shared, type ScenarioId } from "../model";
import { sources } from "../sources";

const root = process.cwd();

describe("plan sources", () => {
  it("cites every registered source, and registers every citation", () => {
    expect([...citedSources].sort()).toEqual(Object.keys(sources).sort());
  });

  it("gives every source a publisher, title, date and https link", () => {
    for (const [id, s] of Object.entries(sources)) {
      expect(s.publisher && s.title && s.date, id).toBeTruthy();
      expect(s.url, id).toMatch(/^https:\/\//);
    }
  });

  it("lists on the deck's last slide exactly what the slides cite", () => {
    const read = (f: string) => fs.readFileSync(path.join(root, f), "utf8");
    const used = new Set([...read("src/pages/pitch/slides.tsx").matchAll(/<S id="([^"]+)"/g)].map((m) => m[1]));
    // The market chart cites its own rows.
    for (const e of [...visionMarket2026, ...edgeSoftware2026]) used.add(e.source);
    expect([...deckSources].sort()).toEqual([...used].sort());
  });
});

describe("plan model", () => {
  const ids = Object.keys(scenarios) as ScenarioId[];

  it.each(ids)("adds up for the %s case", (id) => {
    for (const y of byYear(runScenario(id))) {
      expect(y.revenueApi + y.revenueTeam + y.revenueContracts).toBeCloseTo(y.revenue, 2);
    }
  });

  it("orders the scenarios", () => {
    const arr = (id: ScenarioId) => byYear(runScenario(id))[2].arr;
    expect(arr("downside")).toBeLessThan(arr("base"));
    expect(arr("base")).toBeLessThan(arr("upside"));
    expect(shared.raise).toBe(1_000_000);
  });
});

it("has PDFs that match the pages (if this fails: npm run build && npm run pdf)", () => {
  const dir = path.join(root, "public/downloads");
  expect(fs.readFileSync(path.join(dir, "content-hash.txt"), "utf8").trim()).toBe(contentHash(root));
  for (const f of ["openeye-business-plan.pdf", "openeye-pitch-deck.pdf"]) {
    expect(fs.readFileSync(path.join(dir, f)).subarray(0, 5).toString()).toBe("%PDF-");
  }
});
