import { afterEach, describe, expect, it, vi } from "vitest";

import {
  ApiError,
  type ChatEvent,
  MAX_UPLOAD_BYTES,
  deleteDoc,
  docFileUrl,
  getAdminMe,
  getConversation,
  getMe,
  listAdminTickets,
  listConversations,
  listDocs,
  login,
  logout,
  sourceLabel,
  streamChat,
  uploadDoc,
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

describe("knowledge base calls", () => {
  const DOC = { id: "d-1", title: "Webhooks guide", status: "processing" };

  it("lists the documents with the admin cookie", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => [DOC] });
    vi.stubGlobal("fetch", fetchMock);

    await expect(listDocs()).resolves.toEqual([DOC]);

    expect(fetchMock.mock.calls[0][0]).toMatch(/\/admin\/docs$/);
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ credentials: "include" });
  });

  it("uploads the file itself as the body, as a PDF, with its name in the query", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => DOC });
    vi.stubGlobal("fetch", fetchMock);
    const file = new File(["%PDF-1.4"], "Q&A guide.pdf", { type: "application/pdf" });

    await expect(uploadDoc(file)).resolves.toEqual(DOC);

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toMatch(/\/admin\/docs\?filename=Q%26A%20guide\.pdf$/);
    expect(init).toMatchObject({ method: "POST", credentials: "include", body: file });
    expect(init.headers).toEqual({ "Content-Type": "application/pdf" });
  });

  it("fails with the status when the upload is refused", async () => {
    mockFetchOnce({ ok: false, status: 413 });

    await expect(uploadDoc(new File(["x"], "a.pdf"))).rejects.toMatchObject({ status: 413 });
  });

  it("deletes one document", async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true });
    vi.stubGlobal("fetch", fetchMock);

    await deleteDoc("d-1");

    expect(fetchMock.mock.calls[0][0]).toMatch(/\/admin\/docs\/d-1$/);
    expect(fetchMock.mock.calls[0][1]).toMatchObject({ method: "DELETE", credentials: "include" });
  });

  it("links to the original PDF", () => {
    expect(docFileUrl("d-1")).toMatch(/\/admin\/docs\/d-1\/file$/);
  });

  it("allows files up to 10 MB", () => {
    expect(MAX_UPLOAD_BYTES).toBe(10 * 1024 * 1024);
  });
});

describe("sourceLabel", () => {
  const source = { doc_id: "d", doc_title: "Webhooks guide", text: "t" };

  it("is just the title for a doc without pages", () => {
    expect(sourceLabel(source)).toBe("Webhooks guide");
    expect(sourceLabel({ ...source, pages: [] })).toBe("Webhooks guide");
  });

  it("adds the page, or the pages", () => {
    expect(sourceLabel({ ...source, pages: [2] })).toBe("Webhooks guide (p. 2)");
    expect(sourceLabel({ ...source, pages: [2, 3] })).toBe("Webhooks guide (pp. 2, 3)");
  });
});
