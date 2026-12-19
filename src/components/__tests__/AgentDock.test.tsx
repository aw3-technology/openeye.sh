import { beforeEach, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

const auth = vi.hoisted(() => ({ value: { user: { id: "u1" }, isDemo: false } }));
vi.mock("@/hooks/useAuth", () => ({ useAuth: () => auth.value }));

const { AgentDock } = await import("@/components/agent-dock/AgentDock");
const { AskAgentButton } = await import("@/components/agent-dock/AskAgentButton");
const { dock } = await import("@/components/agent-dock/dock-state");

const show = () =>
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <AskAgentButton />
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
  const button = screen.getByRole("button", { name: /Ask OpenEye/ });
  expect(screen.queryByLabelText("Message the OpenEye agent")).toBeNull();
  fireEvent.click(button);
  expect(button).toHaveAttribute("aria-expanded", "true");
  expect(screen.getByLabelText("Message the OpenEye agent")).toHaveFocus();
  fireEvent.click(screen.getByRole("button", { name: "Close agent" }));
  expect(screen.queryByLabelText("Message the OpenEye agent")).toBeNull();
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
