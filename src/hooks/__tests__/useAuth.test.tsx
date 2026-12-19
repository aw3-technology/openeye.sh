import { describe, it, expect, vi, beforeEach } from "vitest";
import { act, renderHook } from "@testing-library/react";

const { session } = vi.hoisted(() => ({
  session: { current: { data: null as unknown, isPending: false } },
}));

vi.mock("@/lib/auth-client", () => ({
  authClient: { useSession: () => session.current, signOut: vi.fn() },
}));

import { AuthProvider, useAuth } from "@/hooks/useAuth";

const realUser = { id: "real-1", email: "a@example.com", name: "A", createdAt: "2026-01-01T00:00:00Z" };

describe("useAuth demo mode", () => {
  beforeEach(() => {
    localStorage.clear();
    session.current = { data: null, isPending: false };
  });

  it("signs in as the demo user without a session", () => {
    const { result } = renderHook(() => useAuth(), { wrapper: AuthProvider });
    act(() => result.current.signInAsDemo());
    expect(result.current.isDemo).toBe(true);
    expect(result.current.user?.id).toBe("demo-user-000");
  });

  it("a real session replaces a leftover demo flag and clears it", () => {
    localStorage.setItem("openeye_demo_user", "true");
    session.current = { data: { user: realUser }, isPending: false };
    const { result } = renderHook(() => useAuth(), { wrapper: AuthProvider });
    expect(result.current.isDemo).toBe(false);
    expect(result.current.user?.id).toBe("real-1");
    expect(localStorage.getItem("openeye_demo_user")).toBeNull();
  });
});
