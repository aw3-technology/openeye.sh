import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const schema = readFileSync(resolve(__dirname, "../../../db/schema.sql"), "utf8");

describe("db/schema.sql", () => {
  it("keeps api_usage_log rows when their API key is deleted", () => {
    // 2026-12-19: a paid call made with a key deleted 9 s later vanished from the log.
    const fk = /constraint api_usage_log_api_key_id_fkey\s+foreign key \(api_key_id\) references api_keys \(id\) on delete (\w+ ?\w*)/;
    expect(schema.match(fk)?.[1]).toBe("set null");
  });
});
