import { pool } from "./db.js";

/**
 * Lets the proven owner of an email into an account whose address was never
 * confirmed. Better Auth only links a provider to a local account with a
 * verified email; accounts imported from Lovable Cloud and password accounts
 * from before email confirmation (2026-12-01) have none, so 1Profile sign-in
 * failed for them with account_not_linked (2026-12-19).
 *
 * Call only with an email the provider itself reports as verified. Whoever set
 * a password on the unconfirmed account never proved they own the address, so
 * the password and open sessions go: otherwise someone could register another
 * person's email in advance and keep access after the owner signs in. The owner
 * can set a new password with "Forgot password?".
 *
 * One statement, so it is atomic. Does nothing for new or confirmed accounts.
 */
export async function claimUnverifiedAccount(email: string): Promise<void> {
  const { rowCount } = await pool.query(
    `with claimed as (
       update "user" set "emailVerified" = true, "updatedAt" = now()
       where "email" = $1 and not "emailVerified"
       returning "id"
     ), dropped_passwords as (
       delete from "account" where "providerId" = 'credential' and "userId" in (select "id" from claimed)
     ), dropped_sessions as (
       delete from "session" where "userId" in (select "id" from claimed)
     )
     select "id" from claimed`,
    [email.toLowerCase()],
  );
  if (rowCount) console.log("[auth] unconfirmed account claimed through a verified provider email");
}
