import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { ChatEvent } from "@/lib/api";

import { TracePanel } from "./TracePanel";

describe("TracePanel", () => {
  it("shows a hint when there are no trace events yet", () => {
    render(<TracePanel events={[]} />);

    expect(screen.getByText(/tool calls and retrieved sources/i)).toBeInTheDocument();
  });

  it("labels a search_docs call with its query", () => {
    const events: ChatEvent[] = [
      { kind: "tool_call", name: "search_docs", arguments: { query: "rotate API key" } },
    ];
    render(<TracePanel events={events} />);

    expect(screen.getByText(/searching docs: "rotate api key"/i)).toBeInTheDocument();
  });

  it("labels a get_account call generically, without leaking an id", () => {
    const events: ChatEvent[] = [{ kind: "tool_call", name: "get_account", arguments: {} }];
    render(<TracePanel events={events} />);

    expect(screen.getByText(/looking up your account/i)).toBeInTheDocument();
  });

  it("labels a create_ticket call with its subject", () => {
    const events: ChatEvent[] = [
      {
        kind: "tool_call",
        name: "create_ticket",
        arguments: { subject: "Double charge" },
      },
    ];
    render(<TracePanel events={events} />);

    expect(screen.getByText(/filing a ticket: "double charge"/i)).toBeInTheDocument();
  });

  it("marks a step done only once its result has arrived", () => {
    const events: ChatEvent[] = [
      { kind: "tool_call", name: "get_account", arguments: {} },
      { kind: "tool_result", name: "get_account", result: { plan: "pro" } },
      { kind: "tool_call", name: "search_docs", arguments: { query: "seats" } },
    ];
    render(<TracePanel events={events} />);

    expect(screen.getByLabelText("done")).toBeInTheDocument();
    expect(screen.getByLabelText("in progress")).toBeInTheDocument();
  });

  it("capitalises the plan name", () => {
    const events: ChatEvent[] = [
      { kind: "tool_result", name: "get_account", result: { plan: "pro" } },
    ];
    render(<TracePanel events={events} />);

    expect(screen.getByText("Pro")).toBeInTheDocument();
  });

  it("renders cited doc chunks for a confident search_docs result", () => {
    const events: ChatEvent[] = [
      {
        kind: "tool_result",
        name: "search_docs",
        result: {
          confident: true,
          chunks: [{ doc_id: "api-keys", doc_title: "API Keys", text: "Rotate from Settings." }],
        },
      },
    ];
    render(<TracePanel events={events} />);

    expect(screen.getByText("API Keys")).toBeInTheDocument();
    expect(screen.getByText("Rotate from Settings.")).toBeInTheDocument();
  });

  it("shows each chunk of a PDF with its page, without duplicate keys", () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    const events: ChatEvent[] = [
      {
        kind: "tool_result",
        name: "search_docs",
        result: {
          confident: true,
          chunks: [
            { doc_id: "kb-1", doc_title: "Webhooks guide", text: "Page two text.", page: 2 },
            { doc_id: "kb-1", doc_title: "Webhooks guide", text: "Page three text.", page: 3 },
            { doc_id: "rotate", doc_title: "Rotating an API Key", text: "Open Settings." },
          ],
        },
      },
    ];
    render(<TracePanel events={events} />);

    expect(screen.getByText("Webhooks guide (p. 2)")).toBeInTheDocument();
    expect(screen.getByText("Webhooks guide (p. 3)")).toBeInTheDocument();
    expect(screen.getByText("Rotating an API Key")).toBeInTheDocument();
    expect(error).not.toHaveBeenCalled();
    error.mockRestore();
  });

  it("shows no-match copy for an unconfident search_docs result", () => {
    const events: ChatEvent[] = [
      { kind: "tool_result", name: "search_docs", result: { confident: false } },
    ];
    render(<TracePanel events={events} />);

    expect(screen.getByText(/no confident match/i)).toBeInTheDocument();
  });

  it("renders account fields for a get_account result", () => {
    const events: ChatEvent[] = [
      {
        kind: "tool_result",
        name: "get_account",
        result: { plan: "Pro", seats_used: 4, renewal_date: "2026-11-01" },
      },
    ];
    render(<TracePanel events={events} />);

    expect(screen.getByText("Pro")).toBeInTheDocument();
    expect(screen.getByText("4")).toBeInTheDocument();
    expect(screen.getByText("2026-11-01")).toBeInTheDocument();
  });

  it("shows an error for a get_account result that failed", () => {
    const events: ChatEvent[] = [
      { kind: "tool_result", name: "get_account", result: { error: "account not found" } },
    ];
    render(<TracePanel events={events} />);

    expect(screen.getByText("account not found")).toBeInTheDocument();
  });

  it("renders the ticket id and status for a create_ticket result", () => {
    const events: ChatEvent[] = [
      {
        kind: "tool_result",
        name: "create_ticket",
        result: { ticket_id: "TCK-1001", status: "open" },
      },
    ];
    render(<TracePanel events={events} />);

    expect(screen.getByText("TCK-1001")).toBeInTheDocument();
    expect(screen.getByText(/open/)).toBeInTheDocument();
  });
});
