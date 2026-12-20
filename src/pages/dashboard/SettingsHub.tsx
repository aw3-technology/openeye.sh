import { useLocation } from "react-router-dom";
import ConfigEditor from "./ConfigEditor";
import ApiKeys from "./ApiKeys";
import Credits from "./Credits";

/**
 * /dashboard/settings, /settings/api-keys and /settings/credits. The sidebar's
 * Settings panel links all three, so the page shows only the one its path names.
 */
export default function SettingsHub() {
  const path = useLocation().pathname.replace(/\/+$/, "");
  if (path === "/dashboard/settings/api-keys") return <ApiKeys />;
  if (path === "/dashboard/settings/credits") return <Credits />;
  return <ConfigEditor />;
}
