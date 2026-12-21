import { describe, expect, it } from "vitest";
import { addAttachments } from "../attachments";

describe("agent attachments", () => {
  // Empty data means "no longer resent" to /api/agent: the agent told the user an
  // empty file's contents were "no longer shown in this chat" (2026-12-21).
  it("refuses an empty file and keeps the others", async () => {
    const note = new File(["heron"], "note.txt", { type: "text/plain" });
    note.text = async () => "heron"; // jsdom's File has no text()
    const out = await addAttachments([], [new File([""], "empty.txt", { type: "text/plain" }), note]);
    expect(out.attachments.map((a) => a.name)).toEqual(["note.txt"]);
    expect(out.error).toBe("empty.txt is empty.");
  });
});
