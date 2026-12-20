import { beforeEach, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const auth = vi.hoisted(() => ({ value: { user: { id: "u1" }, isDemo: false } }));
vi.mock("@/hooks/useAuth", () => ({ useAuth: () => auth.value }));

const { AgentDock } = await import("@/components/agent-dock/AgentDock");
const { AgentButton } = await import("@/components/agent-dock/AgentButton");
const { dock } = await import("@/components/agent-dock/dock-state");

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <AgentButton />
        <AgentDock />
      </MemoryRouter>
    </QueryClientProvider>,
  );

beforeEach(() => {
  dock.close();
  auth.value = { user: { id: "u1" }, isDemo: false };
});

it("opens from a labelled button and closes again", () => {
  show();
  const name = /^Agent/;
  expect(screen.queryByLabelText("Message the OpenEye agent")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name }));
  expect(screen.queryByRole("button", { name })).toBeNull(); // out of the panel's way
  expect(screen.getByLabelText("Message the OpenEye agent")).toHaveFocus();
  fireEvent.click(screen.getByRole("button", { name: "Close agent" }));
  expect(screen.queryByLabelText("Message the OpenEye agent")).toBeNull();
  expect(screen.getByRole("button", { name })).toHaveFocus();
});

it("toggles with the keyboard shortcut", () => {
  show();
  fireEvent.keyDown(window, { key: "j", metaKey: true });
  expect(screen.getByRole("complementary", { name: "OpenEye agent" })).toBeInTheDocument();
  fireEvent.keyDown(window, { key: "j", ctrlKey: true });
  expect(screen.queryByRole("complementary", { name: "OpenEye agent" })).toBeNull();
});

it("asks the demo user to sign in instead of offering a chat", () => {
  auth.value = { user: { id: "demo-user-000" }, isDemo: true };
  dock.set({ open: true });
  show();
  expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/login");
  expect(screen.queryByLabelText("Message the OpenEye agent")).toBeNull();
});
