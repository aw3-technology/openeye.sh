import { act, render } from "@testing-library/react";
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
const w = window as unknown as { __angelSendChatInstance?: { destroy: () => void } };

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

  it.each(["/", "/pricing", "/docs/quickstart", "/blog"])("loads AngelSend's widget on %s with no launcher of ours", (path) => {
    const { container } = show(path);
    expect(script()?.src).toContain("configId=test-config");
    expect(container.querySelector("button, a")).toBeNull();
  });

  it.each(["/dashboard", "/dashboard/settings", "/login", "/reset-password", "/pitch-deck"])("is not loaded on %s", (path) => {
    show(path);
    expect(script()).toBeNull();
  });

  it("is not loaded when signed in or while the session is loading", () => {
    auth({ user: { id: "u" } });
    show("/").unmount();
    expect(script()).toBeNull();
    auth({ loading: true });
    show("/");
    expect(script()).toBeNull();
  });

  it("survives public navigation and is destroyed at /login", () => {
    show("/");
    const destroy = vi.fn();
    w.__angelSendChatInstance = { destroy };

    act(() => go("/pricing"));
    expect(script()).not.toBeNull();
    expect(destroy).not.toHaveBeenCalled();
    act(() => go("/login"));
    expect(destroy).toHaveBeenCalledOnce();
    expect(script()).toBeNull();
  });

  it("destroys a widget that finishes building after leaving", () => {
    show("/");
    act(() => go("/login"));
    const destroy = vi.fn();
    w.__angelSendChatInstance = { destroy };
    act(() => void vi.advanceTimersByTime(300));
    expect(destroy).toHaveBeenCalledOnce();
  });
});
