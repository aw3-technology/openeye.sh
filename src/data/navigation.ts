import type { LucideIcon } from "lucide-react";
import {
  LayoutDashboard,
  Repeat,
  ImagePlus,
  Video,
  History,
  SlidersHorizontal,
  BarChart3,
  Download,
  Key,
  FileCode,
  GitBranch,
  FlaskConical,
  Coins,
  Radio,
  Rocket,
  Users,
  Wrench,
  Bell,
  Brain,
  Tv2,
  Crosshair,
  Shield,
  Cpu,
  Gauge,
  Settings,
  BookOpen,
  Newspaper,
  ScrollText,
  MessagesSquare,
  Info,
  Presentation as PresentationIcon,
  Boxes,
  Network,
  Sparkles,
  Github,
  Trophy,
  PlayCircle,
  Tag,
  Terminal,
  Plug,
  Cloud,
  Scale,
  ScanEye,
  UserRound,
} from "lucide-react";

export interface NavLink {
  href: string;
  label: string;
}

export interface NavDropdown {
  label: string;
  items: NavLink[];
}

export interface DashboardNavItem {
  label: string;
  icon: LucideIcon;
  path: string;
}

/** One icon on the dashboard's rail, and the pages its panel lists. */
export interface DashboardSection {
  label: string;
  icon: LucideIcon;
  items: DashboardNavItem[];
}

export type NavItem = NavLink | NavDropdown;

export function isDropdown(item: NavItem): item is NavDropdown {
  return "items" in item;
}

export const GITHUB_URL = "https://github.com/aw3-technology/openeye.sh";

/** Mega-menu types for the public navbar */
export interface MegaMenuLink {
  href: string;
  label: string;
  description?: string;
  icon?: LucideIcon;
  external?: boolean;
}

export interface MegaMenuColumn {
  heading: string;
  links: MegaMenuLink[];
}

export interface MegaMenu {
  label: string;
  columns: MegaMenuColumn[];
  feature?: MegaMenuLink;
}

/** Public site navigation (Navbar) — mega-menu format */
export const publicMegaMenus: MegaMenu[] = [
  {
    label: "Product",
    columns: [
      {
        heading: "Platform",
        links: [
          { href: "/", label: "Overview", description: "Perception engine for agents & robots", icon: Sparkles },
          { href: "/models", label: "Models", description: "YOLO, depth, VLM adapters", icon: Boxes },
          { href: "/architecture", label: "Architecture", description: "How OpenEye fits together", icon: Network },
          { href: "/use-cases", label: "Use Cases", description: "Where teams ship OpenEye", icon: Crosshair },
        ],
      },
      {
        heading: "Try it",
        links: [
          { href: "/demo", label: "Live Demo", description: "Run perception in the browser", icon: PlayCircle },
          { href: "/dashboard", label: "Dashboard", description: "Inference, fleet & metrics", icon: LayoutDashboard },
          { href: "/pricing", label: "Pricing", description: "Free to self-host, pay per call in the cloud", icon: Tag },
        ],
      },
    ],
    feature: {
      href: "/demo",
      label: "Try the Live Demo",
      description: "Stream your camera through OpenEye in under a minute",
      icon: PlayCircle,
    },
  },
  {
    label: "Resources",
    columns: [
      {
        heading: "Learn",
        links: [
          { href: "/docs", label: "Docs", description: "Install, run & integrate", icon: BookOpen },
          { href: "/blog", label: "Blog", description: "Engineering notes & releases", icon: Newspaper },
          { href: "/changelog", label: "Changelog", description: "What shipped recently", icon: ScrollText },
        ],
      },
      {
        heading: "Company",
        links: [
          { href: "/about", label: "About", description: "Mission & team", icon: Info },
          { href: "/community", label: "Community", description: "Join the conversation", icon: MessagesSquare },
          { href: "/pitch-deck", label: "Pitch Deck", description: "The case for OpenEye, with sources", icon: PresentationIcon },
          { href: "/business-plan", label: "Business Plan", description: "Market, model, projections & risks", icon: ScrollText },
          { href: "/presentation", label: "Product Slides", description: "Models, architecture & safety", icon: Boxes },
        ],
      },
    ],
  },
  {
    label: "Developers",
    columns: [
      {
        heading: "Build",
        links: [
          { href: "/docs", label: "Documentation", description: "CLI, API & adapters", icon: BookOpen },
          { href: "/computer-vision-cli", label: "Computer Vision CLI", description: "Pull, run & serve YOLO, SAM 2, depth", icon: Terminal },
          { href: "/mcp-server-for-vision", label: "MCP Server", description: "Vision tools for Claude & Cursor", icon: Plug },
          { href: "/object-detection-api", label: "Object Detection API", description: "Hosted /v1 for agents", icon: Cloud },
          { href: "/models", label: "Model Registry", description: "Pretrained model catalog", icon: Boxes },
        ],
      },
      {
        heading: "Open source",
        links: [
          { href: GITHUB_URL, label: "GitHub", description: "Star, fork & contribute", icon: Github, external: true },
          { href: "/compare", label: "Compare", description: "vs Ollama, Roboflow, Ultralytics", icon: Scale },
          { href: "/hackathon", label: "Hackathon", description: "Build on OpenEye", icon: Trophy },
          { href: "/community", label: "Community", description: "Get help from devs", icon: MessagesSquare },
        ],
      },
    ],
    feature: {
      href: GITHUB_URL,
      label: "Star us on GitHub",
      description: "OpenEye is fully open-source — drop a star to follow along",
      icon: Github,
      external: true,
    },
  },
];

/** Legacy flat nav (kept for backward compat with tests/components) */
export const publicNavItems: NavItem[] = [
  { href: "/docs", label: "Docs" },
  { href: "/pricing", label: "Pricing" },
  {
    label: "Resources",
    items: [
      { href: "/demo", label: "Demo" },
      { href: "/pitch-deck", label: "Pitch Deck" },
      { href: "/business-plan", label: "Business Plan" },
      { href: "/blog", label: "Blog" },
    ],
  },
];

/** Dashboard sidebar: sections on the rail, pages in the panel. A section opens its first page. */
export const dashboardSections: DashboardSection[] = [
  {
    label: "Home",
    icon: LayoutDashboard,
    items: [
      { label: "Overview", icon: LayoutDashboard, path: "/dashboard" },
      { label: "Metrics", icon: BarChart3, path: "/dashboard/metrics" },
      { label: "Export", icon: Download, path: "/dashboard/export" },
    ],
  },
  {
    label: "Live",
    icon: Video,
    items: [
      { label: "Live Demo", icon: Tv2, path: "/dashboard/demo" },
      { label: "Live Stream", icon: Video, path: "/dashboard/live" },
      { label: "Agentic Loop", icon: Crosshair, path: "/dashboard/agentic" },
    ],
  },
  {
    label: "Perception",
    icon: ScanEye,
    items: [
      { label: "Inference", icon: ImagePlus, path: "/dashboard/inference" },
      { label: "History", icon: History, path: "/dashboard/history" },
      { label: "Scene Graph", icon: GitBranch, path: "/dashboard/scene-graph" },
    ],
  },
  {
    label: "Models",
    icon: Cpu,
    items: [
      { label: "Registry", icon: Cpu, path: "/dashboard/models" },
      { label: "Settings", icon: SlidersHorizontal, path: "/dashboard/models/settings" },
      { label: "Benchmark", icon: Gauge, path: "/dashboard/models/benchmark" },
    ],
  },
  {
    // The perception agent loop. Not "Agent": that is the chat panel (AgentButton).
    label: "Autonomy",
    icon: Repeat,
    items: [
      { label: "Agent Loop", icon: Repeat, path: "/dashboard/agent" },
      { label: "Memory", icon: Brain, path: "/dashboard/memory" },
    ],
  },
  {
    label: "Fleet",
    icon: Radio,
    items: [
      { label: "Fleet Overview", icon: Radio, path: "/dashboard/fleet" },
      { label: "Deployments", icon: Rocket, path: "/dashboard/fleet/deployments" },
      { label: "Device Groups", icon: Users, path: "/dashboard/fleet/groups" },
      { label: "Maintenance", icon: Wrench, path: "/dashboard/fleet/maintenance" },
      { label: "Alerts", icon: Bell, path: "/dashboard/fleet/alerts" },
    ],
  },
  {
    label: "Operations",
    icon: FlaskConical,
    items: [
      { label: "MLOps", icon: FlaskConical, path: "/dashboard/mlops" },
      { label: "Governance", icon: Shield, path: "/dashboard/governance" },
    ],
  },
  {
    label: "Settings",
    icon: Settings,
    items: [
      { label: "Config", icon: FileCode, path: "/dashboard/settings" },
      { label: "API Keys", icon: Key, path: "/dashboard/settings/api-keys" },
      { label: "Credits", icon: Coins, path: "/dashboard/settings/credits" },
      { label: "Profile", icon: UserRound, path: "/dashboard/profile" },
    ],
  },
];

/**
 * The section and page for a dashboard URL. The longest matching path wins, so
 * /models/settings is "Settings", not also "Registry", and a detail page such
 * as /fleet/devices/1 belongs to its parent. Unknown URLs get Home, no page.
 */
export function findDashboardPage(pathname: string): { section: DashboardSection; item?: DashboardNavItem } {
  let best: { section: DashboardSection; item?: DashboardNavItem } = { section: dashboardSections[0] };
  for (const section of dashboardSections) {
    for (const item of section.items) {
      const matches =
        pathname.replace(/\/+$/, "") === item.path ||
        (item.path !== "/dashboard" && pathname.startsWith(`${item.path}/`));
      if (matches && item.path.length > (best.item?.path.length ?? 0)) best = { section, item };
    }
  }
  return best;
}
