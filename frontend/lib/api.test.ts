import { afterEach, describe, expect, it, vi } from "vitest";

import {
  ApiError,
  type ChatEvent,
  getAdminMe,
  getConversation,
  getMe,
  listAdminTickets,
  listConversations,
  login,
  logout,
  streamChat,
} from "./api";

function sseBlock(event: string, data: unknown): string {
  return `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
}

function streamFromChunks(chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder();
  let i = 0;
  return new ReadableStream({
    pull(controller) {
      if (i >= chunks.length) {
        controller.close();
        return;
      }
      controller.enqueue(encoder.encode(chunks[i]));
      i += 1;
    },
  });
}

function mockFetchOnce(response: Record<string, unknown>) {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response as unknown as Response));
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("streamChat", () => {
  it("parses tool_call, tool_result, and final events in order", async () => {
    const body =
      sseBlock("tool_call", { name: "search_docs", arguments: { query: "api keys" } }) +
      sseBlock("tool_result", { name: "search_docs", result: { confident: true, chunks: [] } }) +
      sseBlock("final", {
        reply: "You rotate keys from Settings.",
        tool_calls: ["search_docs"],
        cited_doc_ids: ["api-keys"],
        ticket_id: null,
      });

    mockFetchOnce({ ok: true, body: streamFromChunks([body]) });

    const events: ChatEvent[] = [];
    await streamChat("How do I rotate an API key?", (e) => events.push(e));

    expect(events).toEqual([
      { kind: "tool_call", name: "search_docs", arguments: { query: "api keys" } },
      {
        kind: "tool_result",
        name: "search_docs",
        result: { confident: true, chunks: [] },
      },
      {
        kind: "final",
        reply: "You rotate keys from Settings.",
        tool_calls: ["search_docs"],
        cited_doc_ids: ["api-keys"],
        ticket_id: null,
      },
    ]);
  });

  it("reassembles an SSE block split across multiple stream chunks", async () => {
    const whole = sseBlock("final", {
      reply: "hi",
      tool_calls: [],
      cited_doc_ids: [],
      ticket_id: null,
    });
    const splitPoint = Math.floor(whole.length / 2);

    mockFetchOnce({
      ok: true,
      body: streamFromChunks([whole.slice(0, splitPoint), whole.slice(splitPoint)]),
    });

    const events: ChatEvent[] = [];
    await streamChat("hello", (e) => events.push(e));

    expect(events).toEqual([
      { kind: "final", reply: "hi", tool_calls: [], cited_doc_ids: [], ticket_id: null },
    ]);
  });

  it("posts the query with the login cookie and no account id", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue({ ok: true, body: streamFromChunks([]) } as unknown as Response);
    vi.stubGlobal("fetch", fetchMock);

    await streamChat("what plan am I on?", () => {});

    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/chat"),
      expect.objectContaining({ method: "POST", credentials: "include" }),
    );
    const body = JSON.parse(fetchMock.mock.calls[0][1].body);
    expect(body).toEqual({ query: "what plan am I on?", history: [] });
    expect(body).not.toHaveProperty("account_id");
  });

  it("sends earlier turns as history and the conversation id", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue({ ok: true, body: streamFromChunks([]) } as unknown as Response);
    vi.stubGlobal("fetch", fetchMock);
    const history = [{ role: "user" as const, content: "How do I rotate a key?" }];

    await streamChat("and revoke?", () => {}, { history, conversationId: "c-1" });

    const body = JSON.parse(fetchMock.mock.calls[0][1].body);
    expect(body.history).toEqual(history);
    expect(body.conversation_id).toBe("c-1");
  });

  it("throws when the response is not ok", async () => {
    mockFetchOnce({ ok: false, status: 500, body: streamFromChunks([]) });

    await expect(streamChat("hi", () => {})).rejects.toThrow("500");
  });
});

describe("login and sessions", () => {
  it("posts the credentials to the customer or the admin login", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true } as unknown as Response);
    vi.stubGlobal("fetch", fetchMock);

    await login("ops@aeon.example", "pw", false);
    await login("admin@acme.example", "pw", true);

    expect(fetchMock.mock.calls[0][0]).toMatch(/\/auth\/login$/);
    expect(fetchMock.mock.calls[1][0]).toMatch(/\/auth\/admin\/login$/);
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ method: "POST", credentials: "include" });
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({
      email: "ops@aeon.example",
      password: "pw",
    });
  });

  it("raises an ApiError carrying the status", async () => {
    mockFetchOnce({ ok: false, status: 401 });

    const error = await login("a@b.example", "x").catch((e) => e);

    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(401);
  });

  it("logs out of the right side", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true } as unknown as Response);
    vi.stubGlobal("fetch", fetchMock);

    await logout();
    await logout(true);

    expect(fetchMock.mock.calls[0][0]).toMatch(/\/auth\/logout$/);
    expect(fetchMock.mock.calls[1][0]).toMatch(/\/auth\/admin\/logout$/);
  });

  it("reads who is signed in, with the cookie", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue({ ok: true, json: async () => ({ email: "a@b.example" }) });
    vi.stubGlobal("fetch", fetchMock);

    await expect(getMe()).resolves.toEqual({ email: "a@b.example" });
    await getAdminMe();

    expect(fetchMock.mock.calls[0][0]).toMatch(/\/auth\/me$/);
    expect(fetchMock.mock.calls[1][0]).toMatch(/\/auth\/admin\/me$/);
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ credentials: "include" });
  });

  it("fails with the status when nobody is signed in", async () => {
    mockFetchOnce({ ok: false, status: 401 });

    await expect(getMe()).rejects.toMatchObject({ status: 401 });
  });
});

describe("admin calls", () => {
  it("fetches conversations, one conversation and tickets", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => [] });
    vi.stubGlobal("fetch", fetchMock);

    await listConversations();
    await getConversation("c-1");
    await listAdminTickets();

    expect(fetchMock.mock.calls.map((c) => c[0].replace(/^.*(?=\/admin)/, ""))).toEqual([
      "/admin/conversations",
      "/admin/conversations/c-1",
      "/admin/tickets",
    ]);
  });
});
