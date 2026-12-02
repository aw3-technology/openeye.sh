import { Pool } from "pg";
import { attachDatabasePool } from "@vercel/functions";

/** Shared Neon connection pool (pooled DATABASE_URL). */
export const pool = new Pool({
  // Neon's URL says sslmode=require, which pg 8 already treats as verify-full
  // but warns about on every cold start. Name verify-full so the behavior is
  // explicit and survives pg 9's switch to libpq semantics.
  connectionString: process.env.DATABASE_URL?.replace(/\bsslmode=(prefer|require|verify-ca)\b/, "sslmode=verify-full"),
  max: 5,
  // Neon's pooler drops connections that sit idle; let the pool retire them
  // first so a warm instance rarely holds a dead one. attachDatabasePool also
  // keeps the instance running (and billed) this long after each last query:
  // at 10 s, most database requests on 2026-12-01..02 ran ~10.1 s for a
  // response sent in under 1 s.
  idleTimeoutMillis: 5_000,
});

// An idle client whose connection the server closed ("Connection terminated
// unexpectedly", 2026-11-16) is reported as a pool 'error' event. With no
// listener Node treats it as an uncaught exception and the function crashes.
// The pool has already discarded that client and the next query opens a new
// connection, so there is nothing to recover beyond logging it.
pool.on("error", (err) => {
  console.warn(`[db] idle connection dropped: ${err.message}`);
});

attachDatabasePool(pool);
