import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  ApiError,
  type StoredConversation,
  getAdminMe,
  getConversation,
  listAdminTickets,
  listConversations,
  listDocs,
  logout,
} from "@/lib/api";

import Admin from "./page";

const router = { push: vi.fn(), replace: vi.fn() };
vi.mock("next/navigation", () => ({ useRouter: () => router }));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  getAdminMe: vi.fn(),
  listConversations: vi.fn(),
  getConversation: vi.fn(),
  listAdminTickets: vi.fn(),
  listDocs: vi.fn(),
  logout: vi.fn(),
}));

const SUMMARY = {
  id: "c-1",
  account_id: "acct-1",
  account_name: "Aeon Robotics",
  started_at: "2026-12-16T10:00:00Z",
  first_question: "I was charged twice, refund me.",
  turn_count: 1,
  ticket_ids: ["TCK-1001"],
};

const CONVERSATION: StoredConversation = {
  id: "c-1",
  account_id: "acct-1",
  account_name: "Aeon Robotics",
  started_at: "2026-12-16T10:00:00Z",
  turns: [
    {
      seq: 1,
      user_query: "I was charged twice, refund me.",
      reply: "I've filed ticket TCK-1001.",
      ticket_id: "TCK-1001",
      created_at: "2026-12-16T10:00:05Z",
      events: [
        { kind: "tool_call", name: "search_docs", arguments: { query: "refund" } },
        {
          kind: "tool_result",
          name: "search_docs",
          result: {
            confident: true,
            chunks: [{ doc_id: "refund-policy", doc_title: "Refund Policy", text: "Refunds are..." }],
          },
        },
        {
          kind: "final",
          reply: "I've filed ticket TCK-1001.",
          tool_calls: ["search_docs"],
          cited_doc_ids: ["refund-policy"],
          ticket_id: "TCK-1001",
          sources: [{ doc_id: "refund-policy", doc_title: "Refund Policy", text: "Refunds are..." }],
        },
      ],
    },
  ],
};

const TICKET = {
  id: "TCK-1001",
  account_id: "acct-1",
  account_name: "Aeon Robotics",
  subject: "Double charge",
  summary: "Charged twice this month",
  priority: "high",
  status: "open",
  conversation_id: "c-1",
  turn: 1,
};

function signedIn() {
  vi.mocked(getAdminMe).mockResolvedValue({ email: "admin@acmecloud.example", role: "admin" });
  vi.mocked(listConversations).mockResolvedValue([SUMMARY]);
  vi.mocked(getConversation).mockResolvedValue(CONVERSATION);
  vi.mocked(listAdminTickets).mockResolvedValue([TICKET]);
}

afterEach(() => {
  vi.resetAllMocks();
  router.push.mockReset();
  router.replace.mockReset();
});

describe("Admin panel", () => {
  it("sends anyone who is not an admin to the admin login", async () => {
    vi.mocked(getAdminMe).mockRejectedValue(new ApiError(401, "no"));
    render(<Admin />);

    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/admin/login"));
  });

  it("says so when the panel cannot be loaded for another reason", async () => {
    vi.mocked(getAdminMe).mockRejectedValue(new Error("network"));
    render(<Admin />);

    expect(await screen.findByText(/couldn't load the admin panel/i)).toBeInTheDocument();
  });

  it("lists conversations with the account each came from", async () => {
    signedIn();
    render(<Admin />);

    expect(await screen.findByText("I was charged twice, refund me.")).toBeInTheDocument();
    expect(screen.getByText("Aeon Robotics")).toBeInTheDocument();
    expect(screen.getByText("TCK-1001")).toBeInTheDocument();
    expect(screen.getByText("admin@acmecloud.example")).toBeInTheDocument();
  });

  it("shows the answer trace of a conversation: tools, docs searched, source cited", async () => {
    const user = userEvent.setup();
    signedIn();
    render(<Admin />);

    await user.click(await screen.findByRole("button", { name: "I was charged twice, refund me." }));

    expect(getConversation).toHaveBeenCalledWith("c-1");
    expect(await screen.findByText(/customer asked:/i)).toBeInTheDocument();
    expect(screen.getByText(/deskpilot answered:/i)).toBeInTheDocument();
    expect(screen.getByText('Searching docs: "refund"')).toBeInTheDocument();
    const sources = screen.getByText("Sources cited").nextElementSibling as HTMLElement;
    expect(within(sources).getByText("Refund Policy")).toBeInTheDocument();
    expect(screen.getByText(/ticket filed:/i)).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Answer trace" })).toHaveAttribute("aria-selected", "true");
  });

  it("shows the pages a PDF source was cited from in the trace", async () => {
    const user = userEvent.setup();
    signedIn();
    const turn = CONVERSATION.turns[0];
    vi.mocked(getConversation).mockResolvedValue({
      ...CONVERSATION,
      turns: [
        {
          ...turn,
          events: [
            {
              kind: "final",
              reply: "Check the HMAC.",
              tool_calls: ["search_docs"],
              cited_doc_ids: ["kb-1"],
              ticket_id: null,
              sources: [
                { doc_id: "kb-1", doc_title: "Webhooks guide", text: "HMAC.", pages: [2] },
              ],
            },
          ],
        },
      ],
    });
    render(<Admin />);

    await user.click(await screen.findByRole("button", { name: "I was charged twice, refund me." }));

    const sources = (await screen.findByText("Sources cited")).nextElementSibling as HTMLElement;
    expect(within(sources).getByText("Webhooks guide (p. 2)")).toBeInTheDocument();
  });

  it("has a Knowledge base tab with the uploaded PDFs", async () => {
    const user = userEvent.setup();
    signedIn();
    vi.mocked(listDocs).mockResolvedValue([
      {
        id: "d-1",
        title: "Webhooks guide",
        filename: "webhooks-guide.pdf",
        status: "ready",
        failure_reason: null,
        page_count: 3,
        chunk_count: 7,
        size_bytes: 5775,
        uploaded_at: "2026-12-22T10:00:00Z",
      },
    ]);
    render(<Admin />);
    await screen.findByText("I was charged twice, refund me.");

    await user.click(screen.getByRole("tab", { name: "Knowledge base" }));

    expect(await screen.findByRole("link", { name: "Webhooks guide" })).toBeInTheDocument();
    expect(screen.getByLabelText("Upload PDF")).toBeInTheDocument();
  });

  it("asks for a conversation to be picked when the trace tab is empty", async () => {
    const user = userEvent.setup();
    signedIn();
    render(<Admin />);
    await screen.findByText("I was charged twice, refund me.");

    await user.click(screen.getByRole("tab", { name: "Answer trace" }));

    expect(screen.getByText(/pick a conversation/i)).toBeInTheDocument();
  });

  it("lists tickets and opens the chat each came from", async () => {
    const user = userEvent.setup();
    signedIn();
    render(<Admin />);
    await screen.findByText("I was charged twice, refund me.");

    await user.click(screen.getByRole("tab", { name: "Tickets" }));
    expect(await screen.findByText("Double charge")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "View the chat" }));

    expect(getConversation).toHaveBeenCalledWith("c-1");
    expect(await screen.findByText(/customer asked:/i)).toBeInTheDocument();
  });

  it("marks a ticket that did not come from a chat", async () => {
    const user = userEvent.setup();
    signedIn();
    vi.mocked(listAdminTickets).mockResolvedValue([{ ...TICKET, conversation_id: null, turn: null }]);
    render(<Admin />);

    await user.click(await screen.findByRole("tab", { name: "Tickets" }));

    expect(await screen.findByText("Not from chat")).toBeInTheDocument();
  });

  it("says when there is nothing yet", async () => {
    const user = userEvent.setup();
    signedIn();
    vi.mocked(listConversations).mockResolvedValue([]);
    vi.mocked(listAdminTickets).mockResolvedValue([]);
    render(<Admin />);

    expect(await screen.findByText("No conversations yet.")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Tickets" }));
    expect(await screen.findByText("No tickets yet.")).toBeInTheDocument();
  });

  it("shows an error when a list cannot be loaded", async () => {
    const user = userEvent.setup();
    signedIn();
    vi.mocked(listConversations).mockRejectedValue(new Error("x"));
    vi.mocked(listAdminTickets).mockRejectedValue(new Error("x"));
    render(<Admin />);

    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't load conversations/i);
    await user.click(screen.getByRole("tab", { name: "Tickets" }));
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent(/couldn't load tickets/i),
    );
  });

  it("shows an error when one conversation cannot be opened", async () => {
    const user = userEvent.setup();
    signedIn();
    vi.mocked(getConversation).mockRejectedValue(new Error("x"));
    render(<Admin />);

    await user.click(await screen.findByRole("button", { name: "I was charged twice, refund me." }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't load that conversation/i);
  });

  it("shows turns that cited nothing and filed no ticket", async () => {
    const user = userEvent.setup();
    signedIn();
    vi.mocked(getConversation).mockResolvedValue({
      ...CONVERSATION,
      turns: [
        {
          ...CONVERSATION.turns[0],
          ticket_id: null,
          events: [
            {
              kind: "final",
              reply: "Hi.",
              tool_calls: [],
              cited_doc_ids: [],
              ticket_id: null,
              sources: [],
            },
          ],
        },
      ],
    });
    render(<Admin />);

    await user.click(await screen.findByRole("button", { name: "I was charged twice, refund me." }));

    expect(await screen.findByText("None")).toBeInTheDocument();
    expect(screen.queryByText(/ticket filed:/i)).not.toBeInTheDocument();
  });

  it("signs out to the admin login", async () => {
    const user = userEvent.setup();
    signedIn();
    vi.mocked(logout).mockResolvedValue(undefined);
    render(<Admin />);

    await user.click(await screen.findByRole("button", { name: "Sign out" }));

    expect(logout).toHaveBeenCalledWith(true);
    expect(router.replace).toHaveBeenCalledWith("/admin/login");
  });
});
