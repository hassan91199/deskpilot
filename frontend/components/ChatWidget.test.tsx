import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, type ChatEvent, streamChat } from "@/lib/api";

import { ChatWidget } from "./ChatWidget";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  streamChat: vi.fn(),
}));

const mockedStreamChat = vi.mocked(streamChat);

function replyWith(reply: string, conversation_id = "conv-1") {
  mockedStreamChat.mockImplementation(async (_query, onEvent) => {
    onEvent({ kind: "tool_call", name: "get_account", arguments: {} });
    onEvent({
      kind: "final",
      reply,
      tool_calls: ["get_account"],
      cited_doc_ids: [],
      ticket_id: null,
      sources: [],
      conversation_id,
    });
  });
}

async function openChat(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole("button", { name: /have a question\? reach out to us/i }));
}

async function ask(user: ReturnType<typeof userEvent.setup>, query: string) {
  await user.type(screen.getByPlaceholderText(/ask deskpilot/i), `${query}{Enter}`);
}

afterEach(() => {
  mockedStreamChat.mockReset();
  vi.unstubAllEnvs();
});

describe("ChatWidget", () => {
  it("starts as a button in the corner and opens and closes the chat", async () => {
    const user = userEvent.setup();
    render(<ChatWidget />);

    expect(screen.queryByRole("region", { name: /support chat/i })).not.toBeInTheDocument();
    await openChat(user);
    expect(screen.getByRole("region", { name: /support chat/i })).toBeInTheDocument();
    expect(screen.getByText("Acme Cloud Support")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /close chat/i }));
    expect(screen.queryByRole("region", { name: /support chat/i })).not.toBeInTheDocument();
  });

  it("does not show how an answer was made to the customer", async () => {
    const user = userEvent.setup();
    replyWith("You are on Pro.");
    render(<ChatWidget />);
    await openChat(user);

    await ask(user, "What plan am I on?");

    expect(await screen.findByText("You are on Pro.")).toBeInTheDocument();
    expect(screen.queryByText(/how it answered/i)).not.toBeInTheDocument();
    expect(screen.queryByText("Looking up your account")).not.toBeInTheDocument();
  });

  it("shows the trace only when the development flag is on", async () => {
    vi.stubEnv("NEXT_PUBLIC_SHOW_TRACE", "1");
    const user = userEvent.setup();
    replyWith("You are on Pro.");
    render(<ChatWidget />);
    await openChat(user);

    await ask(user, "What plan am I on?");

    expect(await screen.findByText("Looking up your account")).toBeInTheDocument();
  });

  it("sends the earlier turns and the conversation id with a follow-up", async () => {
    const user = userEvent.setup();
    replyWith("You are on Pro.", "conv-9");
    render(<ChatWidget />);
    await openChat(user);

    await ask(user, "What plan am I on?");
    await screen.findByText("You are on Pro.");
    await ask(user, "And how many seats?");

    const [, , options] = mockedStreamChat.mock.calls[1];
    expect(options?.history).toEqual([
      { role: "user", content: "What plan am I on?" },
      { role: "assistant", content: "You are on Pro." },
    ]);
    expect(options?.conversationId).toBe("conv-9");
    expect(mockedStreamChat.mock.calls[0][2]?.conversationId).toBeUndefined();
  });

  it("asks the customer to sign in again when the session has ended", async () => {
    const user = userEvent.setup();
    mockedStreamChat.mockRejectedValue(new ApiError(401, "no"));
    render(<ChatWidget />);
    await openChat(user);

    await ask(user, "hi");

    expect(await screen.findByText(/please sign in again/i)).toBeInTheDocument();
  });

  it("shows a plain message when support cannot be reached", async () => {
    const user = userEvent.setup();
    mockedStreamChat.mockRejectedValue(new Error("network"));
    render(<ChatWidget />);
    await openChat(user);

    await ask(user, "hi");

    expect(await screen.findByText(/couldn't reach support/i)).toBeInTheDocument();
    expect(screen.queryByText(/deskpilot is thinking/i)).not.toBeInTheDocument();
  });

  it("drops a reply that arrives after the widget is gone", async () => {
    const user = userEvent.setup();
    let signal: AbortSignal | undefined;
    mockedStreamChat.mockImplementation((_query, _onEvent, options) => {
      signal = options?.signal;
      return new Promise(() => {});
    });
    const { unmount } = render(<ChatWidget />);
    await openChat(user);
    await ask(user, "What plan am I on?");

    unmount();

    expect(signal?.aborted).toBe(true);
  });

  it("ignores events that arrive after the turn was aborted", async () => {
    const user = userEvent.setup();
    let deliver: (event: ChatEvent) => void = () => {};
    mockedStreamChat.mockImplementation((_query, onEvent) => {
      deliver = onEvent;
      return new Promise(() => {});
    });
    const { unmount } = render(<ChatWidget />);
    await openChat(user);
    await ask(user, "hi");
    unmount();

    expect(() =>
      deliver({
        kind: "final",
        reply: "late",
        tool_calls: [],
        cited_doc_ids: [],
        ticket_id: null,
        sources: [],
      }),
    ).not.toThrow();
  });
});
