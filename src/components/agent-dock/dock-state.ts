import { useSyncExternalStore } from "react";

/** Panel state, outside React so it survives page changes; mode and width are remembered. */
export interface DockState {
  open: boolean;
  fullscreen: boolean;
  width: number;
}

export const WIDTH_MIN = 340;
export const WIDTH_NORMAL = 400;
export const WIDTH_MAX = 720;
/** Below this the panel covers the page instead of pushing it. */
export const NARROW_QUERY = "(max-width: 1099px)";

const KEY = "openeye.agent.dock";

export const shortcutLabel = () => (/Mac|iPhone|iPad/.test(navigator.userAgent) ? "⌘J" : "Ctrl+J");

export const clampWidth = (w: number) => Math.round(Math.min(WIDTH_MAX, Math.max(WIDTH_MIN, w)));

function load(): DockState {
  const base: DockState = { open: false, fullscreen: false, width: WIDTH_NORMAL };
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? "{}") as Partial<DockState>;
    return {
      ...base,
      // Don't greet a small screen with a panel over the page.
      open: saved.open === true && !window.matchMedia(NARROW_QUERY).matches,
      width: typeof saved.width === "number" ? clampWidth(saved.width) : base.width,
    };
  } catch {
    return base;
  }
}

let state: DockState | null = null;
const listeners = new Set<() => void>();
const get = () => (state ??= load());

export const dock = {
  get,
  set(patch: Partial<DockState>) {
    state = { ...get(), ...patch };
    try {
      localStorage.setItem(KEY, JSON.stringify({ open: state.open, width: state.width }));
    } catch {
      /* storage unavailable */
    }
    listeners.forEach((l) => l());
  },
  toggle: () => dock.set({ open: !get().open, fullscreen: false }),
  close: () => dock.set({ open: false, fullscreen: false }),
  subscribe(listener: () => void) {
    listeners.add(listener);
    return () => void listeners.delete(listener);
  },
};

export const useDock = () => useSyncExternalStore(dock.subscribe, get, get);

export function useMedia(query: string) {
  return useSyncExternalStore(
    (cb) => {
      const mq = window.matchMedia(query);
      mq.addEventListener("change", cb);
      return () => mq.removeEventListener("change", cb);
    },
    () => window.matchMedia(query).matches,
    () => false,
  );
}
