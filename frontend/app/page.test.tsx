import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { type ChatEvent, streamChat } from "@/lib/api";

import Home from "./page";

vi.mock("@/lib/api", () => ({ streamChat: vi.fn() }));

const mockedStreamChat = vi.mocked(streamChat);

function replyWith(reply: string) {
  mockedStreamChat.mockImplementation(async (_query, _accountId, onEvent) => {
    onEvent({ kind: "tool_call", name: "get_account", arguments: {} });
    onEvent({
      kind: "final",
      reply,
      tool_calls: ["get_account"],
      cited_doc_ids: [],
      ticket_id: null,
      sources: [],
    });
  });
}

async function ask(user: ReturnType<typeof userEvent.setup>, query: string) {
  await user.type(screen.getByPlaceholderText(/ask deskpilot/i), `${query}{Enter}`);
}

afterEach(() => {
  mockedStreamChat.mockReset();
});

describe("Home", () => {
  it("does not label the product a demo", () => {
    render(<Home />);

    expect(screen.getByText("Support agent for Acme Cloud")).toBeInTheDocument();
    expect(screen.queryByText(/demo/i)).not.toBeInTheDocument();
  });

  it("sends the earlier turns with a follow-up question", async () => {
    const user = userEvent.setup();
    replyWith("You are on Pro.");
    render(<Home />);

    await ask(user, "What plan am I on?");
    await ask(user, "And how many seats?");

    expect(mockedStreamChat.mock.calls[1][3]?.history).toEqual([
      { role: "user", content: "What plan am I on?" },
      { role: "assistant", content: "You are on Pro." },
    ]);
  });

  it("clears the chat and the side panel when the account changes", async () => {
    const user = userEvent.setup();
    replyWith("You are on Pro.");
    render(<Home />);
    await ask(user, "What plan am I on?");

    await user.selectOptions(screen.getByRole("combobox"), "acct-2");

    expect(screen.queryByText("You are on Pro.")).not.toBeInTheDocument();
    expect(screen.queryByText("Looking up your account")).not.toBeInTheDocument();
  });

  it("drops a reply that arrives after the account has changed", async () => {
    const user = userEvent.setup();
    let deliver: (event: ChatEvent) => void = () => {};
    let signal: AbortSignal | undefined;
    mockedStreamChat.mockImplementation((_query, _accountId, onEvent, options) => {
      deliver = onEvent;
      signal = options?.signal;
      return new Promise(() => {});
    });
    render(<Home />);
    await ask(user, "What plan am I on?");

    await user.selectOptions(screen.getByRole("combobox"), "acct-2");
    deliver({
      kind: "final",
      reply: "You are on Pro.",
      tool_calls: [],
      cited_doc_ids: [],
      ticket_id: null,
      sources: [],
    });

    expect(signal?.aborted).toBe(true);
    expect(screen.queryByText("You are on Pro.")).not.toBeInTheDocument();
    expect(screen.queryByText(/deskpilot is thinking/i)).not.toBeInTheDocument();
  });

  it("collapses and reopens the side panel", async () => {
    const user = userEvent.setup();
    render(<Home />);
    const toggle = screen.getByRole("button", { name: /how it answered/i });

    await user.click(toggle);
    expect(screen.queryByText(/tool calls and retrieved sources/i)).not.toBeInTheDocument();

    await user.click(toggle);
    expect(screen.getByText(/tool calls and retrieved sources/i)).toBeInTheDocument();
  });
});
