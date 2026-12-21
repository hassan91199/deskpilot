"use client";

import { useEffect, useRef, useState } from "react";

import { type Source, sourceLabel } from "@/lib/api";

export type Message = {
  role: "user" | "assistant";
  content: string;
  sources?: Source[];
};

function Avatar() {
  return (
    <span
      aria-hidden="true"
      className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-indigo-600 text-xs font-semibold text-white"
    >
      DP
    </span>
  );
}

function SourceChips({ sources }: { sources: Source[] }) {
  const [openId, setOpenId] = useState<string | null>(null);
  const open = sources.find((s) => s.doc_id === openId);

  return (
    <div className="mt-2">
      <div className="flex flex-wrap gap-1.5">
        {sources.map((source) => (
          <button
            key={source.doc_id}
            type="button"
            aria-expanded={source.doc_id === openId}
            onClick={() => setOpenId(source.doc_id === openId ? null : source.doc_id)}
            className="rounded-full border border-indigo-200 px-2.5 py-0.5 text-xs text-indigo-700 hover:bg-indigo-50 aria-expanded:bg-indigo-50 dark:border-indigo-900 dark:text-indigo-300 dark:hover:bg-indigo-950 dark:aria-expanded:bg-indigo-950"
          >
            {sourceLabel(source)}
          </button>
        ))}
      </div>
      {open && (
        <p
          // jsdom has no scrollIntoView, hence the optional call.
          ref={(el) => el?.scrollIntoView?.({ block: "nearest" })}
          className="mt-2 max-h-48 overflow-y-auto border-l-2 border-indigo-300 pl-3 text-xs whitespace-pre-line text-zinc-600 dark:border-indigo-800 dark:text-zinc-400">
          {open.text}
        </p>
      )}
    </div>
  );
}

function Bubble({ message }: { message: Message }) {
  const isUser = message.role === "user";
  return (
    <div data-bubble className={`flex gap-2 ${isUser ? "justify-end" : "justify-start"}`}>
      {!isUser && <Avatar />}
      <div className="max-w-[80%]">
        <div
          className={`whitespace-pre-wrap rounded-2xl px-3.5 py-2 text-sm ${
            isUser
              ? "bg-indigo-600 text-white"
              : "bg-zinc-100 text-zinc-900 dark:bg-zinc-800 dark:text-zinc-100"
          }`}
        >
          {message.content}
        </div>
        {message.sources && message.sources.length > 0 && (
          <SourceChips sources={message.sources} />
        )}
      </div>
    </div>
  );
}

function Greeting() {
  return (
    <div className="flex gap-2">
      <Avatar />
      <p className="rounded-2xl bg-zinc-100 px-3.5 py-2 text-sm text-zinc-900 dark:bg-zinc-800 dark:text-zinc-100">
        Hi, I&apos;m DeskPilot. How can I help?
      </p>
    </div>
  );
}

export function ChatWindow({
  messages,
  pending,
  onSend,
}: {
  messages: Message[];
  pending: boolean;
  onSend: (query: string) => void;
}) {
  const [input, setInput] = useState("");
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const list = listRef.current;
    if (list) list.scrollTop = list.scrollHeight;
  }, [messages, pending]);

  function submit() {
    const query = input.trim();
    if (!query || pending) return;
    onSend(query);
    setInput("");
  }

  return (
    <div className="flex h-full flex-col">
      <div ref={listRef} data-testid="message-list" className="flex-1 space-y-4 overflow-y-auto p-4">
        {messages.length === 0 && !pending && <Greeting />}
        {messages.map((message, i) => (
          <Bubble key={i} message={message} />
        ))}
        {pending && <p className="pl-9 text-sm text-zinc-400">DeskPilot is thinking…</p>}
      </div>
      <div className="flex gap-2 border-t border-zinc-200 p-3 dark:border-zinc-800">
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") submit();
          }}
          placeholder="Ask DeskPilot…"
          className="min-w-0 flex-1 rounded-lg border border-zinc-300 bg-white px-3 py-2 text-sm text-zinc-900 focus:border-indigo-500 focus:outline-none dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-100"
        />
        <button
          onClick={submit}
          disabled={pending}
          className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
        >
          Send
        </button>
      </div>
    </div>
  );
}
