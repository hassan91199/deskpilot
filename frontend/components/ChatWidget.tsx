"use client";

import { useEffect, useRef, useState } from "react";

import { ChatWindow, type Message } from "@/components/ChatWindow";
import { TracePanel } from "@/components/TracePanel";
import { ApiError, type ChatEvent, streamChat } from "@/lib/api";

// The customer-side help chat: a button in the bottom-right corner that opens a panel. The
// "How it answered" trace is for the admin side (DP-17); it only shows here when
// NEXT_PUBLIC_SHOW_TRACE=1, which is for development.
export function ChatWidget() {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<Message[]>([]);
  const [trace, setTrace] = useState<ChatEvent[]>([]);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const conversationId = useRef<string | undefined>(undefined);
  const turn = useRef<AbortController | null>(null);
  const showTrace = process.env.NEXT_PUBLIC_SHOW_TRACE === "1";

  // Nothing in flight may outlive the widget (it unmounts on sign-out).
  useEffect(() => () => turn.current?.abort(), []);

  async function handleSend(query: string) {
    const controller = new AbortController();
    turn.current = controller;
    const history = messages.map(({ role, content }) => ({ role, content }));

    setMessages((prev) => [...prev, { role: "user", content: query }]);
    setTrace([]);
    setPending(true);
    setError(null);

    try {
      await streamChat(
        query,
        (event: ChatEvent) => {
          if (controller.signal.aborted) return;
          if (event.kind === "final") {
            if (event.conversation_id) conversationId.current = event.conversation_id;
            setMessages((prev) => [
              ...prev,
              { role: "assistant", content: event.reply, sources: event.sources },
            ]);
          } else {
            setTrace((prev) => [...prev, event]);
          }
        },
        { history, conversationId: conversationId.current, signal: controller.signal },
      );
    } catch (err) {
      if (!controller.signal.aborted) {
        setError(
          err instanceof ApiError && err.status === 401
            ? "Your session has ended. Please sign in again."
            : "We couldn't reach support just now. Please try again in a moment.",
        );
      }
    } finally {
      if (!controller.signal.aborted) setPending(false);
    }
  }

  if (!open) {
    return (
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="fixed right-4 bottom-4 z-50 flex items-center gap-2 rounded-full bg-indigo-600 px-5 py-3 text-sm font-medium text-white shadow-lg hover:bg-indigo-500"
      >
        <span aria-hidden="true">💬</span>
        Have a question? Reach out to us
      </button>
    );
  }

  return (
    <section
      aria-label="Support chat"
      className="fixed right-4 bottom-4 z-50 flex h-[34rem] max-h-[calc(100vh-2rem)] w-[24rem] max-w-[calc(100vw-2rem)] flex-col overflow-hidden rounded-2xl border border-zinc-200 bg-white shadow-2xl dark:border-zinc-800 dark:bg-zinc-950"
    >
      <header className="flex items-center justify-between bg-indigo-600 px-4 py-3 text-white">
        <div>
          <h2 className="text-sm font-semibold">Acme Cloud Support</h2>
          <p className="text-xs text-indigo-100">Ask us anything about your account</p>
        </div>
        <button
          type="button"
          aria-label="Close chat"
          onClick={() => setOpen(false)}
          className="rounded px-2 py-1 text-lg leading-none hover:bg-indigo-500"
        >
          ×
        </button>
      </header>
      {error && (
        <p className="border-b border-red-200 bg-red-50 px-4 py-2 text-sm text-red-700 dark:border-red-900 dark:bg-red-950 dark:text-red-300">
          {error}
        </p>
      )}
      <div className="min-h-0 flex-1">
        <ChatWindow messages={messages} pending={pending} onSend={handleSend} />
      </div>
      {showTrace && (
        <aside
          aria-label="How it answered"
          className="max-h-40 overflow-y-auto border-t border-zinc-200 p-3 dark:border-zinc-800"
        >
          <TracePanel events={trace} />
        </aside>
      )}
    </section>
  );
}
