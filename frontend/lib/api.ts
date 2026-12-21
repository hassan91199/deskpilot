// Talks to DeskPilot's FastAPI backend (deskpilot/api.py). `streamChat`
// parses the raw SSE body itself instead of using `EventSource`, since
// EventSource can't send a POST body and `/chat` needs one. Every call sends
// the login cookie (credentials: "include"); which account a chat belongs to
// is decided by the server from that login, never sent from here.

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export type ToolCallEvent = {
  kind: "tool_call";
  name: string;
  arguments: Record<string, unknown>;
};

export type ToolResultEvent = {
  kind: "tool_result";
  name: string;
  result: Record<string, unknown>;
};

export type FinalEvent = {
  kind: "final";
  reply: string;
  tool_calls: string[];
  cited_doc_ids: string[];
  ticket_id: string | null;
  sources: Source[];
  conversation_id?: string;
};

export type Source = {
  doc_id: string;
  doc_title: string;
  text: string;
  // Only for a PDF from the knowledge base: the pages the answer drew on, in order.
  pages?: number[];
};

// "Title", or for a PDF "Title (p. 2)" / "Title (pp. 2, 3)": the same wording the
// backend puts in a reply's Sources line.
export function sourceLabel(source: Source): string {
  const pages = source.pages ?? [];
  if (pages.length === 0) return source.doc_title;
  return `${source.doc_title} (${pages.length === 1 ? "p." : "pp."} ${pages.join(", ")})`;
}

export type HistoryMessage = {
  role: "user" | "assistant";
  content: string;
};

export type ChatEvent = ToolCallEvent | ToolResultEvent | FinalEvent;

export type Account = {
  id: string;
  name: string;
  email: string;
  plan: string;
  seats_used: number;
  seat_limit: number;
  billing_cycle: string;
  renewal_date: string;
  status: string;
};

function parseSseBlock(block: string): { event: string; data: string } | null {
  const lines = block.split("\n");
  const eventLine = lines.find((l) => l.startsWith("event: "));
  const dataLine = lines.find((l) => l.startsWith("data: "));
  if (!eventLine || !dataLine) return null;
  return {
    event: eventLine.slice("event: ".length),
    data: dataLine.slice("data: ".length),
  };
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const response = await fetch(`${API_BASE_URL}${path}`, { credentials: "include", ...init });
  if (!response.ok) {
    throw new ApiError(response.status, `Request to ${path} failed: ${response.status}`);
  }
  return response;
}

const JSON_HEADERS = { "Content-Type": "application/json" };

export type Me = { email: string; role: string; account: Account | null };
export type AdminMe = { email: string; role: string };

export async function login(email: string, password: string, admin = false): Promise<void> {
  await request(admin ? "/auth/admin/login" : "/auth/login", {
    method: "POST",
    headers: JSON_HEADERS,
    body: JSON.stringify({ email, password }),
  });
}

export async function logout(admin = false): Promise<void> {
  await request(admin ? "/auth/admin/logout" : "/auth/logout", { method: "POST" });
}

export async function getMe(): Promise<Me> {
  return (await request("/auth/me")).json();
}

export async function getAdminMe(): Promise<AdminMe> {
  return (await request("/auth/admin/me")).json();
}

export async function streamChat(
  query: string,
  onEvent: (event: ChatEvent) => void,
  {
    history = [],
    conversationId,
    signal,
  }: { history?: HistoryMessage[]; conversationId?: string; signal?: AbortSignal } = {},
): Promise<void> {
  const response = await request("/chat", {
    method: "POST",
    headers: JSON_HEADERS,
    body: JSON.stringify({ query, history, conversation_id: conversationId }),
    signal,
  });
  if (!response.body) {
    throw new Error("Chat request failed: no response body");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let separatorIndex = buffer.indexOf("\n\n");
    while (separatorIndex !== -1) {
      const block = buffer.slice(0, separatorIndex);
      buffer = buffer.slice(separatorIndex + 2);
      const parsed = parseSseBlock(block);
      if (parsed) {
        const data = JSON.parse(parsed.data);
        onEvent({ kind: parsed.event, ...data } as ChatEvent);
      }
      separatorIndex = buffer.indexOf("\n\n");
    }
  }
}

// ---------- admin side ----------

export type ConversationSummary = {
  id: string;
  account_id: string;
  account_name: string;
  started_at: string;
  first_question: string;
  turn_count: number;
  ticket_ids: string[];
};

export type StoredTurn = {
  seq: number;
  user_query: string;
  reply: string;
  events: ChatEvent[];
  ticket_id: string | null;
  created_at: string;
};

export type StoredConversation = {
  id: string;
  account_id: string;
  account_name: string;
  started_at: string;
  turns: StoredTurn[];
};

export type AdminTicket = {
  id: string;
  account_id: string;
  account_name: string;
  subject: string;
  summary: string;
  priority: string;
  status: string;
  conversation_id: string | null;
  turn: number | null;
};

export async function listConversations(): Promise<ConversationSummary[]> {
  return (await request("/admin/conversations")).json();
}

export async function getConversation(id: string): Promise<StoredConversation> {
  return (await request(`/admin/conversations/${id}`)).json();
}

export async function listAdminTickets(): Promise<AdminTicket[]> {
  return (await request("/admin/tickets")).json();
}

// ---------- knowledge base (admin): PDFs the agent can answer from ----------

export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;

export type KbDocument = {
  id: string;
  title: string;
  filename: string;
  status: "processing" | "ready" | "failed";
  failure_reason: string | null;
  page_count: number | null;
  chunk_count: number | null;
  size_bytes: number;
  uploaded_at: string;
};

export async function listDocs(): Promise<KbDocument[]> {
  return (await request("/admin/docs")).json();
}

// The PDF itself is the request body (no multipart), named in the query string. The
// server answers at once with the document "processing" and finishes in the background.
export async function uploadDoc(file: File): Promise<KbDocument> {
  const response = await request(`/admin/docs?filename=${encodeURIComponent(file.name)}`, {
    method: "POST",
    headers: { "Content-Type": "application/pdf" },
    body: file,
  });
  return response.json();
}

export async function deleteDoc(id: string): Promise<void> {
  await request(`/admin/docs/${id}`, { method: "DELETE" });
}

// A plain link: the browser sends the admin cookie when it opens it.
export function docFileUrl(id: string): string {
  return `${API_BASE_URL}/admin/docs/${id}/file`;
}
