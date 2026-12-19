/**
 * The dashboard agent's tools: the list the model sees (api/agent.ts) and the
 * titles the cards show. They run in the browser (src/agent/tools.ts) with the
 * signed-in user's own session, so the agent can reach only what they can.
 *
 * `read` tools run straight away. `write` tools change something and always
 * wait for the user to press Approve. Nothing that returns a secret (creating
 * an API key, registering a device) is a tool: the key would go to the model.
 */

export type ToolKind = "read" | "write";

export interface ToolDef {
  name: string;
  title: string;
  kind: ToolKind;
  description: string;
  parameters: {
    type: "object";
    properties: Record<string, Record<string, unknown>>;
    required?: string[];
    additionalProperties: false;
  };
}

const str = (description: string, extra: Record<string, unknown> = {}) => ({ type: "string", description, ...extra });

const def = (
  kind: ToolKind,
  name: string,
  title: string,
  description: string,
  properties: ToolDef["parameters"]["properties"] = {},
  required: string[] = [],
): ToolDef => ({
  name,
  title,
  kind,
  description,
  parameters: { type: "object", properties, ...(required.length ? { required } : {}), additionalProperties: false },
});

export const TOOL_DEFS: ToolDef[] = [
  def("read", "get_credits", "Check credits", "The user's OpenEye credit balance and their most recent credit transactions."),
  def("read", "list_api_keys", "List API keys", "The user's API keys: name, visible prefix, created and last used. Never the key itself."),
  def("read", "list_inference_history", "Read inference history", "Recent detection and description runs saved from the dashboard, newest first.", {
    limit: { type: "integer", description: "How many runs, 1-50. Default 20." },
  }),
  def("read", "list_devices", "List devices", "Devices in the user's fleet with status, tags, firmware, model and last heartbeat.", {
    status: str("Only devices with this status.", { enum: ["pending", "online", "offline", "maintenance", "error", "decommissioned"] }),
  }),
  def("read", "get_device", "Read device", "One device in full, with its latest resource readings.", { device_id: str("Device id from list_devices.") }, ["device_id"]),
  def("read", "list_deployments", "List deployments", "Model deployments with strategy, stage and status."),
  def("read", "get_deployment", "Read deployment", "One deployment and its progress on each device.", { deployment_id: str("Deployment id from list_deployments.") }, ["deployment_id"]),
  def("read", "list_alerts", "List alerts", "Fleet alerts, newest first. Unresolved only unless include_resolved is true.", {
    include_resolved: { type: "boolean", description: "Also return resolved alerts." },
  }),
  def("read", "list_device_groups", "List device groups", "Device groups with their tag filter and device count."),
  def("read", "list_maintenance_windows", "List maintenance windows", "Scheduled maintenance windows."),
  def("read", "search_docs", "Search docs", "Search the OpenEye documentation (CLI, hosted API, SDKs, fleet, errors). Returns matching pages with an excerpt.", { query: str("A few keywords.") }, ["query"]),
  def("read", "read_doc", "Read docs page", "Read one documentation page.", { id: str("Page id from search_docs, e.g. hosted-detect.") }, ["id"]),
  def("read", "open_page", "Open page", "Show the user a dashboard page. Use it when they ask to go somewhere or need to do a step there themselves.", {
    path: str("A dashboard path from the page list, or /dashboard/fleet/devices/<id> or /dashboard/fleet/deployments/<id>."),
  }, ["path"]),

  def("write", "restart_device", "Restart device", "Queue a restart for one device.", { device_id: str("Device id from list_devices.") }, ["device_id"]),
  def("write", "set_device_tags", "Set device tags", "Replace all of a device's tags. Include the existing tags you want to keep.", {
    device_id: str("Device id from list_devices."),
    tags: { type: "object", description: "Tag names to text values.", additionalProperties: { type: "string" } },
  }, ["device_id", "tags"]),
  def("write", "resolve_alert", "Resolve alert", "Mark one fleet alert as resolved.", { alert_id: str("Alert id from list_alerts.") }, ["alert_id"]),
  def("write", "pause_deployment", "Pause deployment", "Pause a deployment that is rolling out.", { deployment_id: str("Deployment id from list_deployments.") }, ["deployment_id"]),
  def("write", "rollback_deployment", "Roll back deployment", "Roll a deployment back to the previous model version.", { deployment_id: str("Deployment id from list_deployments.") }, ["deployment_id"]),
  def("write", "create_device_group", "Create device group", "Create a device group.", { name: str("Group name."), description: str("What the group is for.") }, ["name"]),
  def("write", "schedule_maintenance", "Schedule maintenance", "Schedule a maintenance window for some devices.", {
    name: str("Window name."),
    device_ids: { type: "array", items: { type: "string" }, description: "Device ids from list_devices." },
    starts_at: str("Start as ISO 8601 with a UTC offset."),
    ends_at: str("End as ISO 8601 with a UTC offset."),
  }, ["name", "device_ids", "starts_at", "ends_at"]),
];

export const toolDef = (name: string): ToolDef | undefined => TOOL_DEFS.find((t) => t.name === name);

/** Dashboard pages the agent can open or point to. */
export const AGENT_PAGES: Record<string, string> = {
  "/dashboard": "Overview",
  "/dashboard/demo": "Live Demo",
  "/dashboard/live": "Live Stream",
  "/dashboard/agentic": "Agentic Loop",
  "/dashboard/inference": "Inference: run a model on an image",
  "/dashboard/history": "Inference history",
  "/dashboard/scene-graph": "Scene Graph",
  "/dashboard/models": "Model registry",
  "/dashboard/models/settings": "Model settings",
  "/dashboard/models/benchmark": "Benchmark",
  "/dashboard/metrics": "Metrics",
  "/dashboard/export": "Export",
  "/dashboard/agent": "Agent Loop (perception loop, not this chat)",
  "/dashboard/memory": "Observation memory",
  "/dashboard/mlops": "MLOps",
  "/dashboard/governance": "Governance",
  "/dashboard/settings": "Config",
  "/dashboard/settings/api-keys": "API keys: create or delete keys",
  "/dashboard/settings/credits": "Credits: balance and buying packs",
  "/dashboard/fleet": "Fleet overview: register a device",
  "/dashboard/fleet/deployments": "Deployments",
  "/dashboard/fleet/groups": "Device groups",
  "/dashboard/fleet/maintenance": "Maintenance windows",
  "/dashboard/fleet/alerts": "Fleet alerts",
  "/dashboard/profile": "Profile",
};

/** Own keys only, so a model-supplied "constructor" is never found. (Object.hasOwn needs a newer lib than the app targets.) */
export const has = (o: object, key: string) => Object.prototype.hasOwnProperty.call(o, key);

const DETAIL_PAGE = /^\/dashboard\/fleet\/(devices|deployments)\/[0-9a-f-]{36}$/i;
export const isAgentPage = (path: string) => has(AGENT_PAGES, path) || DETAIL_PAGE.test(path);
