import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { MessageCircle } from "lucide-react";
import { useAuth } from "@/hooks/useAuth";

/**
 * AngelSend support chat for signed-out visitors on the public pages.
 *
 * The launcher is ours; AngelSend's script loads only when it's clicked. The
 * script is third party and stores a visitor ID in localStorage, so visitors
 * who never open the chat don't download it and nothing is stored for them.
 */

// Public ID (it ships in the embed URL). Unset = no widget.
const CONFIG_ID = import.meta.env.VITE_ANGELSEND_CONFIG_ID as string | undefined;
const SCRIPT_ID = "angelsend-chat-widget";
const READY_TIMEOUT_MS = 10_000;

// Pages with a password form, the app itself, and full-screen slide decks.
const EXCLUDED = ["/dashboard", "/login", "/reset-password", "/presentation", "/pitch-deck", "/hackathon"];

type AngelSendWindow = Window & {
  __ANGELSEND_CHAT_LOADED__?: boolean;
  __angelSendChatInstance?: { open: () => void; destroy: () => void };
};

function isChatPath(pathname: string) {
  return !EXCLUDED.some((p) => pathname === p || pathname.startsWith(`${p}/`));
}

export function ChatWidget() {
  const { user, loading } = useAuth();
  const { pathname } = useLocation();
  if (!CONFIG_ID || loading || user || !isChatPath(pathname)) return null;
  return <ChatLauncher configId={CONFIG_ID} />;
}

function ChatLauncher({ configId }: { configId: string }) {
  const [state, setState] = useState<"idle" | "loading" | "open" | "failed">("idle");
  const timer = useRef<ReturnType<typeof setTimeout>>();

  // Unmounting means the visitor signed in or left the public pages.
  useEffect(
    () => () => {
      clearTimeout(timer.current);
      const w = window as AngelSendWindow;
      const script = document.getElementById(SCRIPT_ID);
      if (!script) return;
      script.remove();
      // The widget builds itself asynchronously, so it may appear after this.
      const started = Date.now();
      const teardown = () => {
        if (document.getElementById(SCRIPT_ID)) return; // reopened since
        if (w.__angelSendChatInstance) w.__angelSendChatInstance.destroy();
        else if (Date.now() - started < READY_TIMEOUT_MS) setTimeout(teardown, 250);
      };
      teardown();
    },
    [],
  );

  const open = () => {
    if (state !== "idle") return;
    setState("loading");
    const w = window as AngelSendWindow;

    const started = Date.now();
    const waitForWidget = () => {
      if (w.__angelSendChatInstance) {
        w.__angelSendChatInstance.open();
        setState("open"); // AngelSend's own launcher takes over
      } else if (Date.now() - started < READY_TIMEOUT_MS) {
        timer.current = setTimeout(waitForWidget, 100);
      } else {
        setState("failed");
      }
    };

    const script = document.createElement("script");
    script.id = SCRIPT_ID;
    script.src = `https://invazkujqgdgpkpsingh.supabase.co/functions/v1/intercom-widget?configId=${configId}`;
    script.async = true;
    script.onerror = () => {
      clearTimeout(timer.current);
      setState("failed");
    };
    document.body.appendChild(script);
    waitForWidget();
  };

  const className =
    "print:hidden fixed bottom-5 right-5 z-40 inline-flex items-center gap-2 rounded-full bg-primary px-4 py-3 text-sm font-medium text-primary-foreground shadow-lg transition-opacity hover:opacity-90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background";

  if (state === "open") return null;
  if (state === "failed") {
    return (
      <Link to="/contact" className={className}>
        Chat unavailable. Contact us
      </Link>
    );
  }
  return (
    <button type="button" onClick={open} aria-busy={state === "loading"} className={className}>
      <MessageCircle className="h-5 w-5" aria-hidden />
      {state === "loading" ? "Opening chat…" : "Chat with us"}
    </button>
  );
}
