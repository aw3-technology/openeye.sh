import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeAll, describe, expect, it, vi } from "vitest";

const signOut = vi.hoisted(() => vi.fn().mockResolvedValue(undefined));
vi.mock("@/hooks/useAuth", () => ({
  useAuth: () => ({ user: { email: "ada@example.com", user_metadata: { full_name: "Ada" } }, signOut }),
}));

import { SidebarProvider } from "@/components/ui/sidebar";
import { dashboardSections, findDashboardPage } from "@/data/navigation";
import { DashboardSidebar } from "../DashboardSidebar";

const show = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <SidebarProvider>
        <DashboardSidebar />
      </SidebarProvider>
    </MemoryRouter>,
  );
const rail = () => within(screen.getByRole("navigation", { name: "Dashboard sections" }));

describe("findDashboardPage", () => {
  it("finds every listed page in its own section", () => {
    for (const section of dashboardSections) {
      for (const item of section.items) expect(findDashboardPage(item.path)).toEqual({ section, item });
    }
  });

  it.each([
    ["/dashboard/", "Home", "Overview"],
    ["/dashboard/models/settings", "Models", "Settings"],
    ["/dashboard/fleet/devices/42", "Fleet", "Fleet Overview"],
    ["/dashboard/fleet/deployments/7", "Fleet", "Deployments"],
    ["/dashboard/agentic", "Live", "Agentic Loop"],
    ["/dashboard/nope", "Home", undefined],
  ])("%s is %s > %s", (path, section, item) => {
    const found = findDashboardPage(path);
    expect([found.section.label, found.item?.label]).toEqual([section, item]);
  });
});

describe("DashboardSidebar", () => {
  beforeAll(() => {
    window.innerWidth = 1280;
  });

  it("lists only the current section's pages and marks one", () => {
    show("/dashboard/models/benchmark");
    const pages = within(screen.getByRole("navigation", { name: "Models pages" })).getAllByRole("link");
    expect(pages.map((a) => a.textContent)).toEqual(["Registry", "Settings", "Benchmark"]);
    expect(pages.filter((a) => a.getAttribute("aria-current") === "page").map((a) => a.textContent)).toEqual(["Benchmark"]);
    expect(rail().getByRole("link", { name: "Models" })).toHaveAttribute("aria-current", "true");
  });

  it("switches the panel when a section is picked", () => {
    show("/dashboard");
    fireEvent.click(rail().getByRole("link", { name: "Fleet" }));
    expect(screen.getByRole("navigation", { name: "Fleet pages" })).toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: "Home pages" })).toBeNull();
  });

  it("collapses, and picking a section opens the panel again", () => {
    show("/dashboard");
    fireEvent.click(screen.getByRole("button", { name: "Collapse sidebar" }));
    expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeInTheDocument();
    fireEvent.click(rail().getByRole("link", { name: "Autonomy" }));
    expect(screen.getByRole("button", { name: "Collapse sidebar" })).toBeInTheDocument();
  });

  it("signs out", () => {
    show("/dashboard");
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(signOut).toHaveBeenCalledOnce();
  });
});
