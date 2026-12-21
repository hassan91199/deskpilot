import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  ApiError,
  type KbDocument,
  MAX_UPLOAD_BYTES,
  deleteDoc,
  listDocs,
  uploadDoc,
} from "@/lib/api";

import { KnowledgeBase } from "./KnowledgeBase";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  listDocs: vi.fn(),
  uploadDoc: vi.fn(),
  deleteDoc: vi.fn(),
}));

const READY: KbDocument = {
  id: "d-1",
  title: "Webhooks guide",
  filename: "webhooks-guide.pdf",
  status: "ready",
  failure_reason: null,
  page_count: 3,
  chunk_count: 7,
  size_bytes: 5775,
  uploaded_at: "2026-12-22T10:00:00Z",
};
const PROCESSING: KbDocument = {
  ...READY,
  id: "d-2",
  title: "Uptime policy",
  status: "processing",
  page_count: null,
  chunk_count: null,
};
const FAILED: KbDocument = {
  ...READY,
  id: "d-3",
  title: "Old scan",
  status: "failed",
  failure_reason: "No text could be read from this PDF. It may be a scan of paper pages.",
  page_count: null,
  chunk_count: null,
};

function pdf(name = "guide.pdf") {
  return new File(["%PDF-1.4"], name, { type: "application/pdf" });
}

// userEvent drops files that don't match the input's `accept` unless told not to.
const setup = () => userEvent.setup({ applyAccept: false });

afterEach(() => {
  vi.resetAllMocks();
  vi.restoreAllMocks();
});

describe("KnowledgeBase", () => {
  it("lists each document: title opening the PDF, pages, sections, status, uploaded", async () => {
    vi.mocked(listDocs).mockResolvedValue([READY]);
    render(<KnowledgeBase />);

    const link = await screen.findByRole("link", { name: "Webhooks guide" });
    expect(link).toHaveAttribute("href", expect.stringMatching(/\/admin\/docs\/d-1\/file$/));
    expect(link).toHaveAttribute("target", "_blank");
    const row = link.closest("tr") as HTMLElement;
    expect(within(row).getByText("3")).toBeInTheDocument();
    expect(within(row).getByText("7")).toBeInTheDocument();
    expect(within(row).getByText("Ready")).toBeInTheDocument();
    expect(within(row).getByText(new Date(READY.uploaded_at).toLocaleString())).toBeInTheDocument();
    expect(within(row).getByRole("button", { name: "Delete" })).toBeInTheDocument();
  });

  it("says a document is still being processed, without counts", async () => {
    vi.mocked(listDocs).mockResolvedValue([PROCESSING]);
    render(<KnowledgeBase />);

    const row = (await screen.findByText("Uptime policy")).closest("tr") as HTMLElement;
    expect(within(row).getByText("Processing")).toBeInTheDocument();
    expect(within(row).getAllByText("—")).toHaveLength(2);
  });

  it("shows why a document failed", async () => {
    vi.mocked(listDocs).mockResolvedValue([FAILED]);
    render(<KnowledgeBase />);

    const row = (await screen.findByText("Old scan")).closest("tr") as HTMLElement;
    expect(within(row).getByText("Failed")).toBeInTheDocument();
    expect(within(row).getByText(/may be a scan of paper pages/i)).toBeInTheDocument();
  });

  it("keeps checking while something is processing, then stops", async () => {
    vi.mocked(listDocs)
      .mockResolvedValueOnce([PROCESSING])
      .mockResolvedValueOnce([PROCESSING])
      .mockResolvedValue([{ ...PROCESSING, status: "ready", page_count: 2, chunk_count: 4 }]);
    render(<KnowledgeBase pollMs={10} />);

    expect(await screen.findByText("Processing")).toBeInTheDocument();
    expect(await screen.findByText("Ready")).toBeInTheDocument();

    const calls = vi.mocked(listDocs).mock.calls.length;
    await new Promise((resolve) => setTimeout(resolve, 60));
    expect(vi.mocked(listDocs)).toHaveBeenCalledTimes(calls);
  });

  it("does not poll when nothing is processing", async () => {
    vi.mocked(listDocs).mockResolvedValue([READY, FAILED]);
    render(<KnowledgeBase pollMs={10} />);
    await screen.findByText("Webhooks guide");

    await new Promise((resolve) => setTimeout(resolve, 60));

    expect(vi.mocked(listDocs)).toHaveBeenCalledTimes(1);
  });

  it("stops polling when the tab is left", async () => {
    vi.mocked(listDocs).mockResolvedValue([PROCESSING]);
    const { unmount } = render(<KnowledgeBase pollMs={10} />);
    await screen.findByText("Processing");

    unmount();
    const calls = vi.mocked(listDocs).mock.calls.length;
    await new Promise((resolve) => setTimeout(resolve, 60));

    expect(vi.mocked(listDocs)).toHaveBeenCalledTimes(calls);
  });

  it("keeps the table when a later check fails, and says nothing", async () => {
    vi.mocked(listDocs)
      .mockResolvedValueOnce([PROCESSING])
      .mockRejectedValue(new Error("network"));
    render(<KnowledgeBase pollMs={10} />);
    await screen.findByText("Processing");

    await new Promise((resolve) => setTimeout(resolve, 60));

    expect(screen.getByText("Uptime policy")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("says when there are no documents yet", async () => {
    vi.mocked(listDocs).mockResolvedValue([]);
    render(<KnowledgeBase />);

    expect(await screen.findByText(/no pdfs yet/i)).toBeInTheDocument();
  });

  it("says when the list cannot be loaded", async () => {
    vi.mocked(listDocs).mockRejectedValue(new Error("x"));
    render(<KnowledgeBase />);

    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't load the knowledge base/i);
  });

  it("uploads a chosen PDF and shows it in the table", async () => {
    const user = setup();
    vi.mocked(listDocs).mockResolvedValueOnce([]).mockResolvedValue([PROCESSING]);
    vi.mocked(uploadDoc).mockResolvedValue(PROCESSING);
    render(<KnowledgeBase />);
    await screen.findByText(/no pdfs yet/i);
    const file = pdf();

    await user.upload(screen.getByLabelText("Upload PDF"), file);

    expect(uploadDoc).toHaveBeenCalledWith(file);
    expect(await screen.findByText("Uptime policy")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows the upload as in progress and blocks a second one until it is accepted", async () => {
    const user = setup();
    vi.mocked(listDocs).mockResolvedValue([]);
    let accept: (doc: KbDocument) => void = () => {};
    vi.mocked(uploadDoc).mockReturnValue(new Promise((resolve) => (accept = resolve)));
    render(<KnowledgeBase />);
    await screen.findByText(/no pdfs yet/i);

    await user.upload(screen.getByLabelText(/upload pdf/i), pdf());

    expect(await screen.findByText("Uploading…")).toBeInTheDocument();
    expect(screen.getByLabelText(/uploading/i)).toBeDisabled();
    accept(PROCESSING);
    await waitFor(() => expect(screen.queryByText("Uploading…")).not.toBeInTheDocument());
  });

  it("refuses a file that is not a PDF without sending it", async () => {
    const user = setup();
    vi.mocked(listDocs).mockResolvedValue([]);
    render(<KnowledgeBase />);
    await screen.findByText(/no pdfs yet/i);

    await user.upload(
      screen.getByLabelText("Upload PDF"),
      new File(["hi"], "notes.txt", { type: "text/plain" }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(/only pdf files/i);
    expect(uploadDoc).not.toHaveBeenCalled();
  });

  it("accepts a PDF whose type the browser did not report", async () => {
    const user = setup();
    vi.mocked(listDocs).mockResolvedValue([]);
    vi.mocked(uploadDoc).mockResolvedValue(PROCESSING);
    render(<KnowledgeBase />);
    await screen.findByText(/no pdfs yet/i);

    await user.upload(screen.getByLabelText("Upload PDF"), new File(["%PDF-"], "Guide.PDF"));

    expect(uploadDoc).toHaveBeenCalled();
  });

  it("refuses a file over 10 MB without sending it", async () => {
    const user = setup();
    vi.mocked(listDocs).mockResolvedValue([]);
    render(<KnowledgeBase />);
    await screen.findByText(/no pdfs yet/i);
    const big = pdf("big.pdf");
    Object.defineProperty(big, "size", { value: MAX_UPLOAD_BYTES + 1 });

    await user.upload(screen.getByLabelText("Upload PDF"), big);

    expect(await screen.findByRole("alert")).toHaveTextContent(/over 10 MB/i);
    expect(uploadDoc).not.toHaveBeenCalled();
  });

  it.each([
    [413, /over 10 MB/i],
    [415, /only pdf files/i],
    [400, /only pdf files/i],
    [500, /couldn't upload/i],
  ])("explains a refused upload (HTTP %i)", async (status, message) => {
    const user = setup();
    vi.mocked(listDocs).mockResolvedValue([]);
    vi.mocked(uploadDoc).mockRejectedValue(new ApiError(status, "no"));
    render(<KnowledgeBase />);
    await screen.findByText(/no pdfs yet/i);

    await user.upload(screen.getByLabelText("Upload PDF"), pdf());

    expect(await screen.findByRole("alert")).toHaveTextContent(message);
  });

  it("explains an upload that failed for another reason", async () => {
    const user = setup();
    vi.mocked(listDocs).mockResolvedValue([]);
    vi.mocked(uploadDoc).mockRejectedValue(new Error("network"));
    render(<KnowledgeBase />);
    await screen.findByText(/no pdfs yet/i);

    await user.upload(screen.getByLabelText("Upload PDF"), pdf());

    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't upload/i);
  });

  it("deletes a document after the admin confirms", async () => {
    const user = setup();
    vi.mocked(listDocs).mockResolvedValueOnce([READY]).mockResolvedValue([]);
    vi.mocked(deleteDoc).mockResolvedValue(undefined);
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<KnowledgeBase />);

    await user.click(await screen.findByRole("button", { name: "Delete" }));

    expect(confirm).toHaveBeenCalledWith(expect.stringContaining("Webhooks guide"));
    expect(deleteDoc).toHaveBeenCalledWith("d-1");
    expect(await screen.findByText(/no pdfs yet/i)).toBeInTheDocument();
  });

  it("keeps the document when the admin does not confirm", async () => {
    const user = setup();
    vi.mocked(listDocs).mockResolvedValue([READY]);
    vi.spyOn(window, "confirm").mockReturnValue(false);
    render(<KnowledgeBase />);

    await user.click(await screen.findByRole("button", { name: "Delete" }));

    expect(deleteDoc).not.toHaveBeenCalled();
    expect(screen.getByText("Webhooks guide")).toBeInTheDocument();
  });

  it("says when a document could not be deleted", async () => {
    const user = setup();
    vi.mocked(listDocs).mockResolvedValue([READY]);
    vi.mocked(deleteDoc).mockRejectedValue(new Error("x"));
    vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<KnowledgeBase />);

    await user.click(await screen.findByRole("button", { name: "Delete" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(/couldn't delete/i);
    expect(screen.getByText("Webhooks guide")).toBeInTheDocument();
  });
});
