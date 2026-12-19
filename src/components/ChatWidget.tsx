import { useEffect } from "react";
import { useLocation } from "react-router-dom";
import { useAuth } from "@/hooks/useAuth";

/**
 * AngelSend support chat for signed-out visitors on the public pages.
 *
 * AngelSend's script draws its own launcher, so we only load it: a launcher of
 * ours on top would sit over theirs and take two clicks to start a chat.
 */

// Public ID (it ships in the embed URL). Unset = no widget.
const CONFIG_ID = import.meta.env.VITE_ANGELSEND_CONFIG_ID as string | undefined;
const SCRIPT_ID = "angelsend-chat-widget";
const READY_TIMEOUT_MS = 10_000;

// Pages with a password form, the app itself, and full-screen slide decks.
const EXCLUDED = ["/dashboard", "/login", "/reset-password", "/presentation", "/pitch-deck", "/hackathon"];

type AngelSendWindow = Window & {
  __angelSendChatInstance?: { destroy: () => void };
};

function isChatPath(pathname: string) {
  return !EXCLUDED.some((p) => pathname === p || pathname.startsWith(`${p}/`));
}

export function ChatWidget() {
  const { user, loading } = useAuth();
  const { pathname } = useLocation();
  if (!CONFIG_ID || loading || user || !isChatPath(pathname)) return null;
  return <ChatLoader configId={CONFIG_ID} />;
}

function ChatLoader({ configId }: { configId: string }) {
  useEffect(() => {
    if (!document.getElementById(SCRIPT_ID)) {
      const script = document.createElement("script");
      script.id = SCRIPT_ID;
      script.src = `https://invazkujqgdgpkpsingh.supabase.co/functions/v1/intercom-widget?configId=${configId}`;
      script.async = true;
      document.body.appendChild(script);
    }

    // Unmounting means the visitor signed in or left the public pages.
    return () => {
      const w = window as AngelSendWindow;
      document.getElementById(SCRIPT_ID)?.remove();
      // The widget builds itself asynchronously, so it may appear after this.
      const started = Date.now();
      const teardown = () => {
        if (document.getElementById(SCRIPT_ID)) return; // loaded again since
        if (w.__angelSendChatInstance) w.__angelSendChatInstance.destroy();
        else if (Date.now() - started < READY_TIMEOUT_MS) setTimeout(teardown, 250);
      };
      teardown();
    };
  }, [configId]);

  return null;
}
