/**
 * The dashboard's two-tier sidebar: a rail of sections, and a panel with the
 * current section's pages. Collapsing (the rail's chevron, the header button or
 * ⌘B / Ctrl+B) leaves the rail; picking a section there opens the panel again.
 */
import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { ChevronLeft, LogOut } from "lucide-react";
import { Sidebar, useSidebar } from "@/components/ui/sidebar";
import { LogoMark } from "@/components/LogoMark";
import { useAuth } from "@/hooks/useAuth";
import { dashboardSections, findDashboardPage, type DashboardNavItem, type DashboardSection } from "@/data/navigation";
import { cn } from "@/lib/utils";

const focusRing = "outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-sidebar-ring";

function RailLink({ section, active, onClick }: { section: DashboardSection; active: boolean; onClick: () => void }) {
  return (
    <Link
      to={section.items[0].path}
      onClick={onClick}
      aria-current={active ? "true" : undefined}
      className={cn(
        "group/rail flex flex-col items-center gap-1 rounded-lg py-1 transition-colors",
        focusRing,
        active ? "text-sidebar-accent-foreground" : "text-sidebar-foreground/70 hover:text-sidebar-accent-foreground",
      )}
    >
      <span
        className={cn(
          "flex h-9 w-9 items-center justify-center rounded-xl border transition-colors",
          active
            ? "border-primary/50 bg-gradient-to-b from-primary/30 to-primary/10 text-primary shadow-[0_0_16px_-2px_hsl(var(--primary)/0.45)]"
            : "border-transparent group-hover/rail:bg-sidebar-accent",
        )}
      >
        <section.icon className="h-[18px] w-[18px]" />
      </span>
      <span className="text-[9.5px] font-medium uppercase leading-4 tracking-[0.06em]">{section.label}</span>
    </Link>
  );
}

function PanelLink({ item, active, onClick }: { item: DashboardNavItem; active: boolean; onClick: () => void }) {
  return (
    <li>
      <Link
        to={item.path}
        onClick={onClick}
        aria-current={active ? "page" : undefined}
        className={cn(
          "flex h-10 items-center gap-3 border-l-2 pl-3.5 pr-4 text-sm transition-colors",
          focusRing,
          active
            ? "border-primary bg-sidebar-accent text-sidebar-accent-foreground"
            : "border-transparent hover:bg-sidebar-accent/60 hover:text-sidebar-accent-foreground",
        )}
      >
        <item.icon className={cn("h-4 w-4 shrink-0", active && "text-primary")} />
        <span className="truncate">{item.label}</span>
      </Link>
    </li>
  );
}

function Avatar({ url, name }: { url?: string; name: string }) {
  const [failedUrl, setFailedUrl] = useState<string>();
  return url && url !== failedUrl ? (
    <img src={url} alt="" className="h-8 w-8 rounded-lg object-cover" onError={() => setFailedUrl(url)} />
  ) : (
    <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary text-sm font-semibold text-primary-foreground">
      {name.charAt(0).toUpperCase()}
    </span>
  );
}

export function DashboardSidebar() {
  const { pathname } = useLocation();
  const { user, signOut } = useAuth();
  const { open, setOpen, isMobile, setOpenMobile, toggleSidebar } = useSidebar();
  const { section, item: current } = findDashboardPage(pathname);

  const fullName = user?.user_metadata?.full_name;
  const name = fullName || user?.email || "User";
  // On a phone the sidebar covers the page, so it closes once a page is picked.
  const closeMobile = () => isMobile && setOpenMobile(false);
  const railButton = cn(
    "flex h-10 w-full items-center justify-center border-t border-sidebar-border text-sidebar-foreground/70 transition-colors hover:bg-sidebar-accent hover:text-sidebar-accent-foreground",
    focusRing,
  );

  return (
    <Sidebar collapsible="icon">
      <div className="flex min-h-0 flex-1 overflow-hidden">
        <div className="flex w-20 shrink-0 flex-col">
          <Link
            to="/"
            aria-label="OpenEye home"
            className={cn("flex h-14 shrink-0 items-center justify-center border-b border-sidebar-border text-foreground", focusRing)}
          >
            <LogoMark className="h-6 w-8" />
          </Link>
          <nav
            aria-label="Dashboard sections"
            className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto px-1 py-3 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
          >
            {dashboardSections.map((s) => (
              <RailLink key={s.label} section={s} active={s === section} onClick={() => !isMobile && !open && setOpen(true)} />
            ))}
          </nav>
          <div className="shrink-0">
            <Link
              to="/dashboard/profile"
              onClick={closeMobile}
              aria-label={`Profile: ${name}`}
              title={name}
              className={cn("flex h-14 items-center justify-center border-t border-sidebar-border transition-colors hover:bg-sidebar-accent", focusRing)}
            >
              <Avatar url={user?.user_metadata?.avatar_url} name={name} />
            </Link>
            <button
              type="button"
              onClick={() => signOut().catch(() => { /* sign-out best effort */ })}
              aria-label="Sign out"
              title="Sign out"
              className={railButton}
            >
              <LogOut className="h-4 w-4" />
            </button>
            {!isMobile && (
              <button
                type="button"
                onClick={toggleSidebar}
                aria-label={open ? "Collapse sidebar" : "Expand sidebar"}
                aria-expanded={open}
                title={open ? "Collapse sidebar" : "Expand sidebar"}
                className={railButton}
              >
                <ChevronLeft className={cn("h-4 w-4 transition-transform", !open && "rotate-180")} />
              </button>
            )}
          </div>
        </div>

        <div className="flex w-52 shrink-0 flex-col border-l border-sidebar-border bg-foreground/[0.025] group-data-[collapsible=icon]:hidden">
          <div className="shrink-0 border-b border-sidebar-border px-4 pb-4 pt-5">
            <p className="text-[10px] font-medium uppercase tracking-[0.16em] text-primary">{section.label}</p>
            <p className="mt-0.5 truncate text-lg font-semibold leading-6 text-sidebar-accent-foreground">
              {current?.label ?? "Dashboard"}
            </p>
          </div>
          <nav aria-label={`${section.label} pages`} className="min-h-0 flex-1 overflow-y-auto py-3">
            <ul className="space-y-0.5">
              {section.items.map((i) => (
                <PanelLink key={i.path} item={i} active={i === current} onClick={closeMobile} />
              ))}
            </ul>
          </nav>
          <div className="shrink-0 border-t border-sidebar-border px-4 py-3">
            <p className="truncate text-sm text-sidebar-accent-foreground">{name}</p>
            {fullName && <p className="truncate text-xs text-sidebar-foreground/70">{user?.email}</p>}
          </div>
        </div>
      </div>
    </Sidebar>
  );
}
