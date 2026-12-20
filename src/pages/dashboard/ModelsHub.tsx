import { useLocation } from "react-router-dom";
import ModelRegistry from "./ModelRegistry";
import ModelSettings from "./ModelSettings";
import Benchmark from "./Benchmark";

/**
 * /dashboard/models, /models/settings and /models/benchmark. The sidebar's Models
 * panel links all three, so the page shows only the one its path names.
 */
export default function ModelsHub() {
  const { pathname } = useLocation();
  const path = pathname.replace(/\/+$/, "");
  if (path === "/dashboard/models/settings") return <ModelSettings />;
  if (path === "/dashboard/models/benchmark") return <Benchmark />;
  return <ModelRegistry />;
}
