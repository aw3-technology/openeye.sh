import { useEffect, useLayoutEffect, useRef } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, ArrowUp, Maximize2, Minimize2, Square, SquarePen, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { agent, countAwaiting, useAgent, type ChatMessage } from "@/agent/session";
import { MAX_MESSAGE_CHARS } from "@/agent/protocol";
import { AgentMarkdown } from "./AgentMarkdown";
import { Orb } from "./Orb";
import { ToolCard } from "./ToolCard";
import { dock, NARROW_QUERY, shortcutLabel, useDock, useMedia } from "./dock-state";

const SUGGESTIONS = [
  { title: "Check my credits", body: "What's left, and what used them", prompt: "How many credits do I have, and what used them?" },
  { title: "Check my fleet", body: "Devices that are offline or raising alerts", prompt: "Are any of my devices offline or raising alerts?" },
  { title: "Call the detection API", body: "A working example in Python", prompt: "Show me how to call the detection API from Python" },
  { title: "Run it on my machine", body: "Install the CLI and pull a model", prompt: "How do I run OpenEye on my own machine?" },
];

export function AgentPanel({ signedIn }: { signedIn: boolean }) {
  const { fullscreen } = useDock();
  const narrow = useMedia(NARROW_QUERY);
  const hasMessages = useAgent((s) => s.messages.length > 0);
  return (
    <div className="relative isolate flex h-full min-h-0 w-full flex-col bg-background">
      <div className="oe-agent-aura" aria-hidden="true" />
      <div className="flex h-14 shrink-0 items-center gap-1 border-b border-foreground/[0.07] pl-4 pr-2">
        <div className="min-w-0 flex-1">
          <h2 className="truncate text-sm font-semibold leading-5">OpenEye agent</h2>
          {signedIn ? <Status /> : null}
        </div>
        {hasMessages ? (
          <Button variant="ghost" size="sm" className="h-8 gap-1.5 px-2 text-xs" onClick={agent.reset}>
            <SquarePen className="h-4 w-4" aria-hidden="true" /> New chat
          </Button>
        ) : null}
        {!narrow ? (
          <Button variant="ghost" size="icon" className="h-8 w-8" onClick={() => dock.set({ fullscreen: !fullscreen })} aria-label={fullscreen ? "Exit full screen" : "Full screen"} title={fullscreen ? "Exit full screen" : "Full screen"}>
            {fullscreen ? <Minimize2 className="h-4 w-4" /> : <Maximize2 className="h-4 w-4" />}
          </Button>
        ) : null}
        <Button variant="ghost" size="icon" className="h-8 w-8" onClick={dock.close} aria-label="Close agent" title={`Close (${shortcutLabel()})`}>
          <X className="h-4 w-4" />
        </Button>
      </div>
      {signedIn ? (
        <>
          <Messages />
          <Composer />
        </>
      ) : (
        <SignIn />
      )}
    </div>
  );
}

function Status() {
  const running = useAgent((s) => s.running);
  const awaiting = useAgent(countAwaiting) > 0;
  return (
    <p className="flex items-center gap-1.5 text-[11px] leading-4 text-muted-foreground" role="status">
      <span className={`h-1.5 w-1.5 rounded-full ${awaiting ? "bg-oe-red" : running ? "animate-pulse bg-oe-blue motion-reduce:animate-none" : "bg-oe-green"}`} />
      {awaiting ? "Waiting for your approval" : running ? "Working" : "Ready"}
    </p>
  );
}

function SignIn() {
  return (
    <div className="m-auto max-w-xs space-y-3 p-6 text-center">
      <Orb size={56} className="mb-2" />
      <p className="text-sm font-medium">Sign in to use the agent</p>
      <p className="text-sm text-muted-foreground">It works with your own credits, devices and alerts, so it needs an account. The demo doesn't have one.</p>
      <Button asChild size="sm">
        <Link to="/login">Sign in</Link>
      </Button>
    </div>
  );
}

function Messages() {
  const messages = useAgent((s) => s.messages);
  const running = useAgent((s) => s.running);
  const scroller = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);

  // Follow the reply unless the user scrolled up to read; a new question always scrolls down.
  useEffect(() => {
    pinned.current = true;
  }, [messages.length]);
  useLayoutEffect(() => {
    const el = scroller.current;
    if (el && pinned.current) el.scrollTop = el.scrollHeight;
  });

  return (
    <div
      ref={scroller}
      onScroll={(e) => {
        const el = e.currentTarget;
        pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 48;
      }}
      className="min-h-0 flex-1 overflow-y-auto overscroll-contain"
    >
      {messages.length === 0 ? (
        <div className="mx-auto flex min-h-full w-full max-w-2xl flex-col justify-center gap-6 px-4 py-6">
          <div className="text-center">
            <Orb size={64} />
            <p className="mt-5 text-lg font-semibold">What should we look at?</p>
            <p className="mx-auto mt-1 max-w-xs text-sm text-muted-foreground">It can look up your credits, devices, deployments and alerts. It asks before it changes anything.</p>
          </div>
          <div className="grid gap-2">
            {SUGGESTIONS.map((s, i) => (
              <button
                key={s.title}
                type="button"
                onClick={() => agent.send(s.prompt)}
                style={{ animationDelay: `${i * 50}ms` }}
                className="group flex items-center gap-3 rounded-xl border bg-card/60 px-3.5 py-3 text-left transition-colors duration-300 animate-in fade-in slide-in-from-bottom-2 fill-mode-both hover:border-primary/40 hover:bg-card focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring motion-reduce:animate-none"
              >
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-medium">{s.title}</span>
                  <span className="block text-xs text-muted-foreground">{s.body}</span>
                </span>
                <ArrowRight className="h-4 w-4 shrink-0 text-muted-foreground transition-[color,transform] group-hover:translate-x-0.5 group-hover:text-primary" aria-hidden="true" />
              </button>
            ))}
          </div>
        </div>
      ) : (
        <div className="mx-auto w-full max-w-2xl space-y-5 p-4" role="log" aria-label="Conversation">
          {messages.map((m, i) => (
            <Message key={m.id} message={m} working={running && i === messages.length - 1} />
          ))}
        </div>
      )}
    </div>
  );
}

function Message({ message, working }: { message: ChatMessage; working: boolean }) {
  if (message.role === "user") {
    const part = message.parts[0];
    return (
      <div className="flex justify-end duration-300 animate-in fade-in slide-in-from-bottom-2 motion-reduce:animate-none">
        <p className="max-w-[85%] whitespace-pre-wrap break-words rounded-2xl rounded-br-md bg-secondary px-3.5 py-2 text-sm text-secondary-foreground">{part.kind === "text" ? part.text : null}</p>
      </div>
    );
  }
  const last = message.parts[message.parts.length - 1];
  const thinking = working && (!last || (last.kind === "tool" && last.status !== "awaiting" && last.status !== "running"));
  return (
    <div className="space-y-2 text-sm leading-relaxed duration-300 animate-in fade-in slide-in-from-bottom-2 motion-reduce:animate-none">
      <p className="flex items-center gap-2 text-xs font-semibold">
        <Orb active={working} size={18} /> OpenEye
      </p>
      {message.parts.map((part, i) => {
        if (part.kind === "text") return <AgentMarkdown key={i} text={part.text} />;
        if (part.kind === "tool") return <ToolCard key={part.id} part={part} />;
        return (
          <p key={i} role="alert" className="rounded-lg border border-destructive/40 bg-destructive/10 px-3 py-2 text-sm">
            {part.message}
            {part.code === "auth" ? <Link to="/login" className="ml-1 font-medium underline underline-offset-2">Sign in</Link> : null}
          </p>
        );
      })}
      {thinking ? <Thinking /> : null}
    </div>
  );
}

function Thinking() {
  return (
    <p className="flex items-center gap-2 text-xs text-muted-foreground">
      <span className="flex gap-1" aria-hidden="true">
        {["bg-oe-blue", "bg-foreground/60", "bg-oe-red"].map((color, i) => (
          <span key={color} className={`h-1.5 w-1.5 animate-pulse rounded-full motion-reduce:animate-none ${color}`} style={{ animationDelay: `${i * 200}ms` }} />
        ))}
      </span>
      Thinking…
    </p>
  );
}

function Composer() {
  const draft = useAgent((s) => s.draft);
  const running = useAgent((s) => s.running);
  const ref = useRef<HTMLTextAreaElement>(null);

  useEffect(() => ref.current?.focus({ preventScroll: true }), []);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [draft]);

  return (
    <form
      className="mx-auto w-full max-w-2xl shrink-0 p-3 pt-0"
      onSubmit={(e) => {
        e.preventDefault();
        agent.send(draft);
      }}
    >
      <div className="flex items-end gap-2 oe-agent-field rounded-2xl border border-input bg-card p-2">
        <textarea
          ref={ref}
          rows={1}
          value={draft}
          maxLength={MAX_MESSAGE_CHARS}
          onChange={(e) => agent.setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing) return;
            e.preventDefault();
            agent.send(draft);
          }}
          placeholder="Ask a question or describe a task"
          aria-label="Message the OpenEye agent"
          className="max-h-40 min-h-8 flex-1 resize-none bg-transparent px-1.5 py-1.5 text-base leading-5 outline-none placeholder:text-muted-foreground md:text-sm md:leading-5"
        />
        {running ? (
          <Button type="button" size="icon" variant="secondary" className="h-8 w-8 shrink-0 rounded-full" onClick={agent.stop} aria-label="Stop">
            <Square className="h-3.5 w-3.5 fill-current" />
          </Button>
        ) : (
          <Button type="submit" size="icon" className="oe-agent-gradient h-8 w-8 shrink-0 rounded-full text-white hover:brightness-110" disabled={!draft.trim()} aria-label="Send">
            <ArrowUp className="h-4 w-4" />
          </Button>
        )}
      </div>
      <p className="flex gap-2 px-1 pt-2 text-xs text-muted-foreground">
        <span className="flex-1">AI can make mistakes. This chat uses no credits.</span>
        <kbd className="hidden font-sans sm:inline">{shortcutLabel()}</kbd>
      </p>
    </form>
  );
}
