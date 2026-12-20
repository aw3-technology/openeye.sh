/**
 * Runs the agent's tools (defined in tool-defs.ts) with the same clients the
 * dashboard pages use, so ownership checks stay on the server.
 */
import * as fleet from "@/lib/fleet-client";
import { api } from "@/lib/api";
import { credApi } from "@/lib/cred-api";
import { getElectrumBalance, getTotalBalance } from "@/types/credits";
import { AGENT_PAGES, has, isAgentPage } from "./tool-defs";

export interface ToolHost {
  navigate(path: string): void;
  /** Refresh fleet pages after a change. */
  refreshFleet(): void;
}

type Args = Record<string, unknown>;

/** What a write tool will do, read from the account (not from the model) for the approval card. */
export interface Preview {
  summary: string;
  details?: string[];
}

interface ReadTool {
  run(args: Args, host: ToolHost): Promise<unknown>;
}
interface WriteTool extends ReadTool {
  preview(args: Args): Promise<Preview>;
}

const MAX_ROWS = 50;

function text(args: Args, key: string): string {
  const v = args[key];
  if (typeof v !== "string" || !v.trim()) throw new Error(`${key} is required`);
  return v.trim();
}

function id(args: Args, key: string): string {
  const v = text(args, key);
  // Ids go into request paths.
  if (!/^[\w-]{1,64}$/.test(v)) throw new Error(`${key} isn't a valid id`);
  return v;
}

const page = <T, R>(rows: T[], pick: (row: T) => R, max = MAX_ROWS) => ({ total: rows.length, shown: Math.min(rows.length, max), rows: rows.slice(0, max).map(pick) });

type Device = Awaited<ReturnType<typeof fleet.getDevice>>;
const deviceRow = (d: Device) => ({
  id: d.id,
  name: d.name,
  type: d.device_type,
  status: d.status,
  tags: d.tags,
  firmware: d.firmware_version,
  model: d.current_model_id,
  model_version: d.current_model_version,
  last_heartbeat_at: d.last_heartbeat_at,
});

type Deployment = Awaited<ReturnType<typeof fleet.getDeployment>>;
const deploymentRow = (d: Deployment) => ({
  id: d.id,
  name: d.name,
  model: d.model_id,
  version: d.model_version,
  strategy: d.strategy,
  status: d.status,
  stage: d.current_stage,
  stages: d.rollout_stages.length,
  rollback_version: d.rollback_version,
  created_at: d.created_at,
});

function tagsOf(args: Args): Record<string, string> {
  const tags = args.tags;
  if (!tags || typeof tags !== "object" || Array.isArray(tags)) throw new Error("tags must be an object");
  return Object.fromEntries(Object.entries(tags).map(([k, v]) => [k, String(v)]));
}

const tagList = (tags: Record<string, string>) => Object.entries(tags).map(([k, v]) => `${k}=${v}`).join(", ") || "none";

function windowOf(args: Args) {
  const starts = new Date(text(args, "starts_at"));
  const ends = new Date(text(args, "ends_at"));
  if (Number.isNaN(+starts) || Number.isNaN(+ends)) throw new Error("starts_at and ends_at must be ISO 8601 times");
  if (ends <= starts) throw new Error("ends_at must be after starts_at");
  const ids = args.device_ids;
  if (!Array.isArray(ids) || !ids.length) throw new Error("device_ids needs at least one device");
  return { name: text(args, "name"), starts, ends, deviceIds: ids.map((v) => id({ v }, "v")) };
}

const when = (d: Date) => d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });

const reads: Record<string, ReadTool> = {
  get_credits: {
    async run() {
      const [balance, recent] = await Promise.all([credApi.getBalance(), credApi.getTransactions(0, 10).catch(() => null)]);
      return {
        openeye_credits: getTotalBalance(balance),
        electrum: getElectrumBalance(balance),
        recent_transactions: recent?.data?.map((t) => ({ type: t.type, amount: t.amount, reason: t.reason ?? t.description, at: t.created_at })) ?? "unavailable",
      };
    },
  },
  list_api_keys: {
    async run() {
      const { data } = await api.list<{ name: string; key_prefix: string; created_at: string; last_used_at: string | null }>("api_keys");
      return page(data, (k) => ({ name: k.name, prefix: k.key_prefix, created_at: k.created_at, last_used_at: k.last_used_at }));
    },
  },
  list_inference_history: {
    async run(args) {
      const limit = Math.min(Math.max(Math.trunc(Number(args.limit)) || 20, 1), MAX_ROWS);
      const { data, count } = await api.list<{ model: string; task: string; image_source: string; object_count: number; inference_ms: number; created_at: string }>("inference_history", { limit, count: 1 });
      return { total: count, rows: data.map((r) => ({ model: r.model, task: r.task, source: r.image_source, objects: r.object_count, ms: r.inference_ms, at: r.created_at })) };
    },
  },
  list_devices: {
    async run(args) {
      return page(await fleet.listDevices(typeof args.status === "string" ? { status: args.status } : undefined), deviceRow);
    },
  },
  get_device: {
    async run(args) {
      const deviceId = id(args, "device_id");
      const [device, readings] = await Promise.all([fleet.getDevice(deviceId), fleet.getResourceHistory(deviceId, 5).catch(() => [])]);
      return { ...deviceRow(device), hardware: device.hardware_specs, config: device.config_overrides, registered_at: device.registered_at, latest_readings: readings };
    },
  },
  list_deployments: {
    async run() {
      return page(await fleet.listDeployments(), deploymentRow);
    },
  },
  get_deployment: {
    async run(args) {
      const deploymentId = id(args, "deployment_id");
      const [deployment, devices] = await Promise.all([fleet.getDeployment(deploymentId), fleet.getDeploymentDevices(deploymentId)]);
      return { ...deploymentRow(deployment), devices: page(devices, (d) => ({ device_id: d.device_id, status: d.status, progress: d.progress, error: d.error_message })) };
    },
  },
  list_alerts: {
    async run(args) {
      const alerts = await fleet.listAlerts(args.include_resolved === true ? undefined : false);
      return page(alerts, (a) => ({ id: a.id, severity: a.severity, type: a.alert_type, title: a.title, message: a.message, device_id: a.device_id, resolved: a.resolved, created_at: a.created_at }));
    },
  },
  list_device_groups: {
    async run() {
      return page(await fleet.listGroups(), (g) => ({ id: g.id, name: g.name, description: g.description, tag_filter: g.tag_filter, devices: g.device_count }));
    },
  },
  list_maintenance_windows: {
    async run() {
      return page(await fleet.listMaintenanceWindows(), (w) => ({ name: w.name, device_ids: w.device_ids, starts_at: w.starts_at, ends_at: w.ends_at, recurrence: w.recurrence, active: w.is_active }));
    },
  },
  search_docs: {
    async run(args) {
      const { searchDocs } = await import("./docs-index");
      const results = searchDocs(text(args, "query"));
      return results.length ? results : "No matching pages.";
    },
  },
  read_doc: {
    async run(args) {
      const { readDoc } = await import("./docs-index");
      const doc = readDoc(text(args, "id"));
      if (!doc) throw new Error("No docs page with that id. Use search_docs to find one.");
      return doc;
    },
  },
  open_page: {
    async run(args, host) {
      const path = text(args, "path");
      if (!isAgentPage(path)) throw new Error("That isn't a dashboard page.");
      host.navigate(path);
      return { opened: path, page: AGENT_PAGES[path] ?? "Detail page" };
    },
  },
};

const writes: Record<string, WriteTool> = {
  restart_device: {
    async preview(args) {
      const d = await fleet.getDevice(id(args, "device_id"));
      return { summary: `Restart ${d.name}`, details: [`Status: ${d.status}`, "It stops working until it has restarted."] };
    },
    run: (args) => fleet.restartDevice(id(args, "device_id")),
  },
  set_device_tags: {
    async preview(args) {
      const d = await fleet.getDevice(id(args, "device_id"));
      return { summary: `Replace the tags on ${d.name}`, details: [`Now: ${tagList(d.tags)}`, `New: ${tagList(tagsOf(args))}`] };
    },
    run: async (args) => deviceRow(await fleet.setTags(id(args, "device_id"), tagsOf(args))),
  },
  resolve_alert: {
    async preview(args) {
      const alertId = id(args, "alert_id");
      const alert = (await fleet.listAlerts()).find((a) => a.id === alertId);
      if (!alert) throw new Error("No alert with that id.");
      return { summary: `Resolve "${alert.title}"`, details: [`Severity: ${alert.severity}`, alert.message].filter(Boolean) };
    },
    run: async (args) => ({ resolved: (await fleet.resolveAlert(id(args, "alert_id"))).resolved }),
  },
  pause_deployment: {
    async preview(args) {
      const d = await fleet.getDeployment(id(args, "deployment_id"));
      return { summary: `Pause ${d.name}`, details: [`${d.model_id} ${d.model_version}, now ${d.status.replace(/_/g, " ")}`] };
    },
    run: async (args) => deploymentRow(await fleet.pauseDeployment(id(args, "deployment_id"))),
  },
  rollback_deployment: {
    async preview(args) {
      const d = await fleet.getDeployment(id(args, "deployment_id"));
      return {
        summary: `Roll back ${d.name}`,
        details: [`${d.model_id} ${d.model_version}, now ${d.status.replace(/_/g, " ")}`, ...(d.rollback_version ? [`Back to: ${d.rollback_version}`] : [])],
      };
    },
    run: async (args) => deploymentRow(await fleet.rollbackDeployment(id(args, "deployment_id"))),
  },
  create_device_group: {
    async preview(args) {
      return { summary: `Create the device group "${text(args, "name")}"`, details: typeof args.description === "string" && args.description ? [args.description] : [] };
    },
    run: async (args) => {
      const g = await fleet.createGroup({ name: text(args, "name"), description: typeof args.description === "string" ? args.description : undefined });
      return { id: g.id, name: g.name };
    },
  },
  schedule_maintenance: {
    async preview(args) {
      const w = windowOf(args);
      const devices = await Promise.all(w.deviceIds.map((d) => fleet.getDevice(d)));
      return { summary: `Schedule "${w.name}"`, details: [`${when(w.starts)} to ${when(w.ends)}`, `Devices: ${devices.map((d) => d.name).join(", ")}`] };
    },
    run: async (args) => {
      const w = windowOf(args);
      const created = await fleet.createMaintenanceWindow({ name: w.name, device_ids: w.deviceIds, starts_at: w.starts.toISOString(), ends_at: w.ends.toISOString() });
      return { id: created.id, name: created.name, starts_at: created.starts_at, ends_at: created.ends_at };
    },
  },
};

export const toolNames = () => [...Object.keys(reads), ...Object.keys(writes)];

/** Null for tools that only read: they need no approval. */
export async function previewTool(name: string, args: Args): Promise<Preview | null> {
  if (has(reads, name)) return null;
  if (!has(writes, name)) throw new Error(`Unknown tool ${name}`);
  return writes[name].preview(args);
}

export async function runTool(name: string, args: Args, host: ToolHost): Promise<unknown> {
  if (has(reads, name)) return reads[name].run(args, host);
  if (!has(writes, name)) throw new Error(`Unknown tool ${name}`);
  try {
    return await writes[name].run(args, host);
  } finally {
    host.refreshFleet();
  }
}
