/**
 * Limits for the dashboard agent (api/agent.ts). The agent is free to signed-in
 * users and spends the same OpenRouter key as POST /v1/describe, so a runaway
 * must stop here before it can use up what paid calls need.
 *
 * Each model call is a row in api_usage_log under AGENT_ENDPOINT with 0
 * credits. Usage reports and the keyless /mcp rate limit leave those rows out
 * (api/_lib/inference.ts).
 */
import { pool } from "./db.js";

export const AGENT_ENDPOINT = "/agent";

const num = (v: string | undefined, fallback: number) => (v && Number(v) > 0 ? Number(v) : fallback);

/** Model calls; one user message takes one to a few. */
const PER_MINUTE = num(process.env.AGENT_STEPS_PER_MINUTE, 20);
const PER_DAY = num(process.env.AGENT_STEPS_PER_DAY, 200);
const GLOBAL_PER_DAY = num(process.env.AGENT_STEPS_PER_DAY_ALL, 5_000);

/** Records this model call, or returns why it can't run. */
export async function admitAgentStep(userId: string, model: string): Promise<string | null> {
  const { rows } = await pool.query(
    `select
       (select count(*)::int from api_usage_log
         where user_id = $1 and endpoint = $2 and created_at > now() - interval '1 minute') as minute,
       (select count(*)::int from api_usage_log
         where user_id = $1 and endpoint = $2 and created_at > now() - interval '1 day') as day,
       (select count(*)::int from api_usage_log
         where endpoint = $2 and created_at > now() - interval '1 day') as everyone`,
    [userId, AGENT_ENDPOINT],
  );
  const { minute, day, everyone } = rows[0] as { minute: number; day: number; everyone: number };
  if (minute >= PER_MINUTE) return "You're sending messages too fast. Wait a minute and try again.";
  if (day >= PER_DAY) return "You've reached today's limit for the agent. Try again tomorrow.";
  if (everyone >= GLOBAL_PER_DAY) return "The agent is at its limit for today. Try again tomorrow.";
  await pool.query(
    `insert into api_usage_log (user_id, endpoint, model, credits_used, status_code) values ($1, $2, $3, 0, 200)`,
    [userId, AGENT_ENDPOINT, model],
  );
  return null;
}
