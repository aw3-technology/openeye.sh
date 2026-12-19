import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, useNavigate } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.hoisted(() => vi.stubEnv("VITE_ANGELSEND_CONFIG_ID", "test-config"));
vi.mock("@/hooks/useAuth", () => ({ useAuth: vi.fn() }));

import { ChatWidget } from "../ChatWidget";
import { useAuth } from "@/hooks/useAuth";

const auth = (over = {}) =>
  vi.mocked(useAuth).mockReturnValue({
    user: null, loading: false, isDemo: false, signOut: vi.fn(), signInAsDemo: vi.fn(), ...over,
  } as ReturnType<typeof useAuth>);

const script = () => document.getElementById("angelsend-chat-widget") as HTMLScriptElement | null;
const button = () => screen.queryByRole("button", { name: /chat with us/i });
const w = window as unknown as { __angelSendChatInstance?: { open: () => void; destroy: () => void } };

let go: (to: string) => void;
function Nav() {
  go = useNavigate();
  return null;
}
const show = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <Nav />
      <ChatWidget />
    </MemoryRouter>,
  );

describe("ChatWidget", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    auth();
  });
  afterEach(() => {
    script()?.remove();
    delete w.__angelSendChatInstance;
    vi.useRealTimers();
  });

  it.each(["/", "/pricing", "/docs/quickstart", "/blog"])("shows on %s without loading the script", (path) => {
    show(path);
    expect(button()).toBeInTheDocument();
    expect(script()).toBeNull();
  });

  it.each(["/dashboard", "/dashboard/settings", "/login", "/reset-password"])("is hidden on %s", (path) => {
    show(path);
    expect(button()).toBeNull();
  });

  it("is hidden when signed in and while the session is loading", () => {
    auth({ user: { id: "u" } });
    show("/").unmount();
    expect(button()).toBeNull();
    auth({ loading: true });
    show("/");
    expect(button()).toBeNull();
  });

  it("loads and opens on click, survives public navigation, and is destroyed at /login", () => {
    show("/");
    fireEvent.click(button()!);
    expect(script()?.src).toContain("configId=test-config");
    const open = vi.fn();
    const destroy = vi.fn();
    w.__angelSendChatInstance = { open, destroy };
    act(() => void vi.advanceTimersByTime(200));
    expect(open).toHaveBeenCalledOnce();

    act(() => go("/pricing"));
    expect(destroy).not.toHaveBeenCalled();
    act(() => go("/login"));
    expect(destroy).toHaveBeenCalledOnce();
    expect(script()).toBeNull();
  });

  it("falls back to the contact page when the chat never starts", () => {
    show("/");
    fireEvent.click(button()!);
    act(() => void vi.advanceTimersByTime(11_000));
    expect(screen.getByRole("link", { name: /contact us/i })).toHaveAttribute("href", "/contact");
  });
});
