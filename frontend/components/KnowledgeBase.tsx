"use client";

import { useCallback, useEffect, useState } from "react";

import {
  ApiError,
  type KbDocument,
  MAX_UPLOAD_BYTES,
  deleteDoc,
  docFileUrl,
  listDocs,
  uploadDoc,
} from "@/lib/api";

function looksLikePdf(file: File) {
  // Some browsers leave the type empty for a file they don't recognise.
  return file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
}

function uploadError(error: unknown) {
  if (error instanceof ApiError && error.status === 413) return "That file is over 10 MB.";
  if (error instanceof ApiError && (error.status === 415 || error.status === 400)) {
    return "Only PDF files can be uploaded.";
  }
  return "Couldn't upload that file. Try again.";
}

function Status({ doc }: { doc: KbDocument }) {
  if (doc.status === "processing") {
    return <span className="text-amber-700 dark:text-amber-400">Processing</span>;
  }
  if (doc.status === "failed") {
    return (
      <>
        <span className="font-medium text-red-700 dark:text-red-400">Failed</span>
        {doc.failure_reason && (
          <span className="block max-w-xs text-xs text-zinc-500">{doc.failure_reason}</span>
        )}
      </>
    );
  }
  return <span className="text-emerald-700 dark:text-emerald-400">Ready</span>;
}

export function KnowledgeBase({ pollMs = 2000 }: { pollMs?: number }) {
  const [docs, setDocs] = useState<KbDocument[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);

  // After an upload or a delete a failure is worth reporting; a background check that
  // fails just leaves the table as it was.
  const refresh = useCallback(async (reportFailure: boolean) => {
    try {
      setDocs(await listDocs());
    } catch {
      if (reportFailure) setError("Couldn't load the knowledge base.");
    }
  }, []);

  useEffect(() => {
    listDocs()
      .then(setDocs)
      .catch(() => setError("Couldn't load the knowledge base."));
  }, []);

  const processing = docs?.some((doc) => doc.status === "processing") ?? false;
  useEffect(() => {
    if (!processing) return;
    const timer = setInterval(() => void refresh(false), pollMs);
    return () => clearInterval(timer);
  }, [processing, pollMs, refresh]);

  async function onPick(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = ""; // so choosing the same file again still counts as a change
    if (!file) return;
    setError(null);
    if (!looksLikePdf(file)) {
      setError("Only PDF files can be uploaded.");
      return;
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      setError("That file is over 10 MB.");
      return;
    }
    setUploading(true);
    try {
      await uploadDoc(file);
      await refresh(true);
    } catch (err) {
      setError(uploadError(err));
    } finally {
      setUploading(false);
    }
  }

  async function onDelete(doc: KbDocument) {
    if (!window.confirm(`Delete "${doc.title}"? DeskPilot will stop answering from it.`)) return;
    setError(null);
    try {
      await deleteDoc(doc.id);
      await refresh(true);
    } catch {
      setError("Couldn't delete that file.");
    }
  }

  return (
    <div>
      <div className="mb-4 flex items-center justify-between gap-4">
        <p className="text-sm text-zinc-600 dark:text-zinc-400">
          PDFs here are searched alongside the built-in help docs when DeskPilot answers.
        </p>
        <label className="cursor-pointer rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 has-[:disabled]:cursor-default has-[:disabled]:opacity-60">
          {uploading ? "Uploading…" : "Upload PDF"}
          <input
            type="file"
            accept="application/pdf"
            className="sr-only"
            disabled={uploading}
            onChange={onPick}
          />
        </label>
      </div>
      {error && (
        <p role="alert" className="mb-4 text-sm text-red-600 dark:text-red-400">
          {error}
        </p>
      )}
      {docs !== null && docs.length === 0 && (
        <p className="text-sm text-zinc-500">No PDFs yet. Upload one and DeskPilot can answer from it.</p>
      )}
      {docs !== null && docs.length > 0 && (
        <table className="w-full text-left text-sm">
          <thead className="text-xs tracking-wide text-zinc-500 uppercase">
            <tr>
              <th className="py-2 pr-4">Title</th>
              <th className="py-2 pr-4">Pages</th>
              <th className="py-2 pr-4">Sections</th>
              <th className="py-2 pr-4">Status</th>
              <th className="py-2 pr-4">Uploaded</th>
              <th className="py-2">
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {docs.map((doc) => (
              <tr key={doc.id} className="border-t border-zinc-200 align-top dark:border-zinc-800">
                <td className="py-2 pr-4">
                  <a
                    href={docFileUrl(doc.id)}
                    target="_blank"
                    rel="noreferrer"
                    className="text-indigo-600 hover:underline"
                  >
                    {doc.title}
                  </a>
                </td>
                <td className="py-2 pr-4">{doc.page_count ?? "—"}</td>
                <td className="py-2 pr-4">{doc.chunk_count ?? "—"}</td>
                <td className="py-2 pr-4">
                  <Status doc={doc} />
                </td>
                <td className="py-2 pr-4 text-zinc-500">
                  {new Date(doc.uploaded_at).toLocaleString()}
                </td>
                <td className="py-2">
                  <button
                    type="button"
                    onClick={() => void onDelete(doc)}
                    className="text-red-600 hover:underline dark:text-red-400"
                  >
                    Delete
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
