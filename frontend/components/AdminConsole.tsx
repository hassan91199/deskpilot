"use client";

import { useEffect, useState } from "react";

import { KnowledgeBase } from "@/components/KnowledgeBase";
import { TracePanel } from "@/components/TracePanel";
import {
  type AdminTicket,
  type ConversationSummary,
  type FinalEvent,
  type StoredConversation,
  type StoredTurn,
  getConversation,
  listAdminTickets,
  listConversations,
  sourceLabel,
} from "@/lib/api";

type Tab = "conversations" | "trace" | "tickets" | "knowledge";

const TABS: [Tab, string][] = [
  ["conversations", "Conversations"],
  ["trace", "Answer trace"],
  ["tickets", "Tickets"],
  ["knowledge", "Knowledge base"],
];

function when(iso: string) {
  return new Date(iso).toLocaleString();
}

function Empty({ children }: { children: string }) {
  return <p className="text-sm text-zinc-500">{children}</p>;
}

function Conversations({
  rows,
  onOpen,
}: {
  rows: ConversationSummary[];
  onOpen: (id: string) => void;
}) {
  if (rows.length === 0) return <Empty>No conversations yet.</Empty>;
  return (
    <table className="w-full text-left text-sm">
      <thead className="text-xs tracking-wide text-zinc-500 uppercase">
        <tr>
          <th className="py-2 pr-4">Account</th>
          <th className="py-2 pr-4">First question</th>
          <th className="py-2 pr-4">Messages</th>
          <th className="py-2 pr-4">Tickets</th>
          <th className="py-2">Started</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.id} className="border-t border-zinc-200 dark:border-zinc-800">
            <td className="py-2 pr-4">{row.account_name}</td>
            <td className="py-2 pr-4">
              <button
                type="button"
                onClick={() => onOpen(row.id)}
                className="text-left text-indigo-600 hover:underline"
              >
                {row.first_question}
              </button>
            </td>
            <td className="py-2 pr-4">{row.turn_count}</td>
            <td className="py-2 pr-4 font-mono">{row.ticket_ids.join(", ") || "none"}</td>
            <td className="py-2 text-zinc-500">{when(row.started_at)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Turn({ turn }: { turn: StoredTurn }) {
  const final = turn.events.find((e): e is FinalEvent => e.kind === "final");
  return (
    <article className="rounded-xl border border-zinc-200 p-4 dark:border-zinc-800">
      <p className="text-xs text-zinc-500">
        Message {turn.seq} · {when(turn.created_at)}
      </p>
      <p className="mt-2 text-sm">
        <span className="font-semibold">Customer asked: </span>
        {turn.user_query}
      </p>
      <p className="mt-1 text-sm whitespace-pre-wrap">
        <span className="font-semibold">DeskPilot answered: </span>
        {turn.reply}
      </p>
      <h3 className="mt-4 mb-2 text-xs font-semibold tracking-wide text-zinc-500 uppercase">
        How it answered
      </h3>
      <TracePanel events={turn.events} />
      <h3 className="mt-4 mb-1 text-xs font-semibold tracking-wide text-zinc-500 uppercase">
        Sources cited
      </h3>
      {final && final.sources.length > 0 ? (
        <ul className="flex flex-wrap gap-1.5">
          {final.sources.map((source) => (
            <li
              key={source.doc_id}
              className="rounded-full border border-indigo-200 px-2.5 py-0.5 text-xs text-indigo-700 dark:border-indigo-900 dark:text-indigo-300"
            >
              {sourceLabel(source)}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-zinc-500">None</p>
      )}
      {turn.ticket_id && (
        <p className="mt-3 text-sm">
          Ticket filed: <span className="font-mono font-medium">{turn.ticket_id}</span>
        </p>
      )}
    </article>
  );
}

function Trace({ conversation }: { conversation: StoredConversation | null }) {
  if (!conversation) return <Empty>Pick a conversation to see how each answer was made.</Empty>;
  return (
    <div className="space-y-4">
      <p className="text-sm text-zinc-600 dark:text-zinc-400">
        {conversation.account_name} · started {when(conversation.started_at)}
      </p>
      {conversation.turns.map((turn) => (
        <Turn key={turn.seq} turn={turn} />
      ))}
    </div>
  );
}

function Tickets({
  rows,
  onOpen,
}: {
  rows: AdminTicket[];
  onOpen: (id: string) => void;
}) {
  if (rows.length === 0) return <Empty>No tickets yet.</Empty>;
  return (
    <table className="w-full text-left text-sm">
      <thead className="text-xs tracking-wide text-zinc-500 uppercase">
        <tr>
          <th className="py-2 pr-4">Ticket</th>
          <th className="py-2 pr-4">Account</th>
          <th className="py-2 pr-4">Subject</th>
          <th className="py-2 pr-4">Priority</th>
          <th className="py-2 pr-4">Status</th>
          <th className="py-2">Chat</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.id} className="border-t border-zinc-200 dark:border-zinc-800">
            <td className="py-2 pr-4 font-mono">{row.id}</td>
            <td className="py-2 pr-4">{row.account_name}</td>
            <td className="py-2 pr-4">
              {row.subject}
              <span className="block text-xs text-zinc-500">{row.summary}</span>
            </td>
            <td className="py-2 pr-4">{row.priority}</td>
            <td className="py-2 pr-4">{row.status}</td>
            <td className="py-2">
              {row.conversation_id ? (
                <button
                  type="button"
                  onClick={() => onOpen(row.conversation_id as string)}
                  className="text-indigo-600 hover:underline"
                >
                  View the chat
                </button>
              ) : (
                <span className="text-zinc-500">Not from chat</span>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function AdminConsole() {
  const [tab, setTab] = useState<Tab>("conversations");
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [tickets, setTickets] = useState<AdminTicket[]>([]);
  const [open, setOpen] = useState<StoredConversation | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    // Refreshed each time a tab is shown, so a chat that just ended appears without a reload.
    if (tab === "conversations") {
      listConversations().then(setConversations).catch(() => setError("Couldn't load conversations."));
    } else if (tab === "tickets") {
      listAdminTickets().then(setTickets).catch(() => setError("Couldn't load tickets."));
    }
  }, [tab]);

  async function openConversation(id: string) {
    setError(null);
    try {
      setOpen(await getConversation(id));
      setTab("trace");
    } catch {
      setError("Couldn't load that conversation.");
    }
  }

  return (
    <div>
      <div role="tablist" className="mb-6 flex gap-1 border-b border-zinc-200 dark:border-zinc-800">
        {TABS.map(([id, label]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            onClick={() => setTab(id)}
            className="border-b-2 border-transparent px-4 py-2 text-sm font-medium text-zinc-600 aria-selected:border-indigo-600 aria-selected:text-indigo-700 dark:text-zinc-400 dark:aria-selected:text-indigo-300"
          >
            {label}
          </button>
        ))}
      </div>
      {error && (
        <p role="alert" className="mb-4 text-sm text-red-600 dark:text-red-400">
          {error}
        </p>
      )}
      {tab === "conversations" && <Conversations rows={conversations} onOpen={openConversation} />}
      {tab === "trace" && <Trace conversation={open} />}
      {tab === "tickets" && <Tickets rows={tickets} onOpen={openConversation} />}
      {tab === "knowledge" && <KnowledgeBase />}
    </div>
  );
}
