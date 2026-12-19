// @vitest-environment node
import fs from "node:fs";
import { describe, expect, it } from "vitest";
import { decodeImage, detect } from "../../../api/_lib/detector";

// Runs the bundled model for real: catches wrong preprocessing, label ids or box math.
describe("hosted detector", () => {
  it("finds the person and the truck in the warehouse photo", async () => {
    const image = decodeImage(fs.readFileSync("src/assets/demo/scene-warehouse.jpg"));
    const { objects } = await detect(image, 0.5);
    expect(objects.map((o) => o.label).sort()).toEqual(["person", "truck"]);
    const { bbox } = objects.find((o) => o.label === "person")!;
    // Reference box from Roboflow's own rfdetr package.
    expect(bbox.x).toBeCloseTo(0.612, 1);
    expect(bbox.y).toBeCloseTo(0.076, 1);
    expect(bbox.w).toBeCloseTo(0.269, 1);
    expect(bbox.h).toBeCloseTo(0.915, 1);
  }, 30_000);
});
