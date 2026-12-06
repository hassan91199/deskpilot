"use client";

import { useRef, useState } from "react";

import { AccountSwitcher } from "@/components/AccountSwitcher";
import { ChatWindow, type Message } from "@/components/ChatWindow";
import { TracePanel } from "@/components/TracePanel";
import { type ChatEvent, streamChat } from "@/lib/api";

export default function Home() {
  const [accountId, setAccountId] = useState("acct-1");
  const [messages, setMessages] = useState<Message[]>([]);
  const [trace, setTrace] = useState<ChatEvent[]>([]);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [traceOpen, setTraceOpen] = useState(true);
  const turn = useRef<AbortController | null>(null);

  // A conversation belongs to one account: nothing on screen, in the history or
  // still in flight may carry over to the next one.
  function changeAccount(id: string) {
    turn.current?.abort();
    setAccountId(id);
    setMessages([]);
    setTrace([]);
    setPending(false);
    setError(null);
  }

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
        accountId,
        (event: ChatEvent) => {
          if (controller.signal.aborted) return;
          if (event.kind === "final") {
            setMessages((prev) => [
              ...prev,
              { role: "assistant", content: event.reply, sources: event.sources },
            ]);
          } else {
            setTrace((prev) => [...prev, event]);
          }
        },
        { history, signal: controller.signal },
      );
    } catch {
      if (!controller.signal.aborted) {
        setError("DeskPilot couldn't reach the backend. Is the API running?");
      }
    } finally {
      if (!controller.signal.aborted) setPending(false);
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <header className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b border-zinc-200 px-4 py-3 dark:border-zinc-800">
        <div className="flex items-center gap-3">
          <span
            aria-hidden="true"
            className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-600 text-sm font-semibold text-white"
          >
            DP
          </span>
          <div>
            <h1 className="text-lg leading-tight font-semibold text-zinc-900 dark:text-zinc-100">
              DeskPilot
            </h1>
            <p className="text-xs text-zinc-500">Support agent for Acme Cloud</p>
          </div>
        </div>
        <AccountSwitcher accountId={accountId} onChange={changeAccount} />
      </header>

      {error && (
        <p className="border-b border-red-200 bg-red-50 px-4 py-2 text-sm text-red-700 dark:border-red-900 dark:bg-red-950 dark:text-red-300">
          {error}
        </p>
      )}

      <div className="flex min-h-0 flex-1 flex-col md:flex-row">
        <div className="min-h-0 flex-1">
          <ChatWindow messages={messages} pending={pending} onSend={handleSend} />
        </div>
        <aside
          className={`min-h-0 overflow-y-auto border-t border-zinc-200 p-4 md:border-t-0 md:border-l dark:border-zinc-800 ${
            traceOpen ? "max-h-[40%] md:max-h-none md:w-80" : ""
          }`}
        >
          <button
            type="button"
            aria-expanded={traceOpen}
            onClick={() => setTraceOpen((open) => !open)}
            className="flex w-full items-center justify-between gap-3 text-xs font-semibold tracking-wide text-zinc-500 uppercase"
          >
            How it answered
            <span aria-hidden="true">{traceOpen ? "−" : "+"}</span>
          </button>
          {traceOpen && (
            <div className="mt-3">
              <TracePanel events={trace} />
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}
