/**
 * Idempotency-Key support for metered /v1 calls. The first request with a key
 * claims a row in api_idempotency_keys; when it succeeds its response is
 * stored there for 24 h and a retry with the same key and the same request gets
 * that response again (header Idempotent-Replayed: true) without a new charge.
 * Same key + different request = 422; same key while the first is running = 409.
 * A failed call releases its claim so the client can retry.
 *
 * Needs the api_idempotency_keys table (db/schema.sql) and
 * OPENEYE_IDEMPOTENCY_ENABLED=true; until then a request carrying the header
 * gets 501 rather than silently losing the guarantee.
 */
import { createHash } from "node:crypto";
import { pool } from "./db.js";
import type { ApiKeyContext } from "./api-key-auth.js";
import { HttpError } from "./http.js";

const TTL_HOURS = 24;
/** Longer than the function's maxDuration (60 s): a claim this old belongs to a call that died. */
const STALE_CLAIM_SECONDS = 120;
const KEY_PATTERN = /^[\x21-\x7e]{1,255}$/;

export const idempotencyEnabled = () => process.env.OPENEYE_IDEMPOTENCY_ENABLED === "true";

export interface Claim {
  apiKeyId: string;
  key: string;
}

export type IdempotencyOutcome = { replay: { status: number; body: unknown } } | { claim: Claim };

/** Hex sha256 of a request's identity (endpoint, options and image bytes). */
export function fingerprint(parts: unknown): string {
  return createHash("sha256").update(stableJson(parts)).digest("hex");
}

/** JSON with sorted object keys, so field order doesn't change the fingerprint. */
function stableJson(value: unknown): string {
  if (Buffer.isBuffer(value)) return JSON.stringify(createHash("sha256").update(value).digest("hex"));
  if (Array.isArray(value)) return `[${value.map(stableJson).join(",")}]`;
  if (value && typeof value === "object") {
    return `{${Object.keys(value)
      .sort()
      .map((k) => `${JSON.stringify(k)}:${stableJson((value as Record<string, unknown>)[k])}`)
      .join(",")}}`;
  }
  return JSON.stringify(value ?? null);
}

/** Validates the header value; null when absent. */
export function idempotencyKey(header: string | string[] | undefined): string | null {
  if (header === undefined) return null;
  const key = (Array.isArray(header) ? header[0] : header).trim();
  if (!KEY_PATTERN.test(key)) throw new HttpError(400, "Idempotency-Key must be 1-255 visible ASCII characters");
  if (!idempotencyEnabled()) {
    throw new HttpError(501, "Idempotency-Key isn't enabled on the hosted API yet. Retry without the header.");
  }
  return key;
}

export async function beginIdempotent(ctx: ApiKeyContext, key: string, endpoint: string, print: string): Promise<IdempotencyOutcome> {
  if (!ctx.apiKeyId) throw new HttpError(400, "Idempotency-Key needs an API key");
  const apiKeyId = ctx.apiKeyId;
  // Expired keys are reusable. Occasionally sweep everyone's expired rows too.
  await pool.query(
    `delete from api_idempotency_keys
      where (api_key_id = $1 and idem_key = $2 and created_at < now() - make_interval(hours => $3))
         or ($4 and created_at < now() - make_interval(hours => $3))`,
    [apiKeyId, key, TTL_HOURS, Math.random() < 0.01],
  );
  const inserted = await pool.query(
    `insert into api_idempotency_keys (api_key_id, idem_key, user_id, endpoint, fingerprint)
     values ($1, $2, $3, $4, $5) on conflict do nothing returning idem_key`,
    [apiKeyId, key, ctx.userId, endpoint, print],
  );
  if (inserted.rows.length) return { claim: { apiKeyId, key } };

  const { rows } = await pool.query(
    `select endpoint, fingerprint, status_code, response,
            extract(epoch from now() - created_at)::int as age
       from api_idempotency_keys where api_key_id = $1 and idem_key = $2`,
    [apiKeyId, key],
  );
  const row = rows[0];
  if (!row) return beginIdempotent(ctx, key, endpoint, print); // released between our insert and select
  if (row.endpoint !== endpoint || row.fingerprint !== print) {
    throw new HttpError(422, "This Idempotency-Key was already used for a different request");
  }
  if (row.status_code !== null) return { replay: { status: row.status_code as number, body: row.response } };
  if ((row.age as number) < STALE_CLAIM_SECONDS) {
    throw new HttpError(409, "A request with this Idempotency-Key is still in progress");
  }
  // The original call died without finishing; take the claim over.
  const taken = await pool.query(
    `update api_idempotency_keys set created_at = now()
      where api_key_id = $1 and idem_key = $2 and status_code is null
        and created_at < now() - make_interval(secs => $3) returning idem_key`,
    [apiKeyId, key, STALE_CLAIM_SECONDS],
  );
  if (!taken.rows.length) throw new HttpError(409, "A request with this Idempotency-Key is still in progress");
  return { claim: { apiKeyId, key } };
}

/** Stores a successful response for replays. Best-effort: the caller already has its answer. */
export async function completeIdempotent(claim: Claim, status: number, body: unknown) {
  try {
    await pool.query(
      `update api_idempotency_keys set status_code = $3, response = $4::jsonb where api_key_id = $1 and idem_key = $2`,
      [claim.apiKeyId, claim.key, status, JSON.stringify(body)],
    );
  } catch (err) {
    console.error("[idempotency] store failed", err);
  }
}

/** Drops an unfinished claim after a failure so the client may retry with the same key. */
export async function releaseIdempotent(claim: Claim) {
  try {
    await pool.query(`delete from api_idempotency_keys where api_key_id = $1 and idem_key = $2 and status_code is null`, [
      claim.apiKeyId,
      claim.key,
    ]);
  } catch (err) {
    console.error("[idempotency] release failed", err);
  }
}
