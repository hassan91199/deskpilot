"""The PDF knowledge base (DP-18): what an admin uploads, and how it becomes searchable.

An upload is stored as-is in `kb_documents` (`InMemoryKbStore` for tests,
`deskpilot.pg_kb_store.PgKbStore` for real) and then `process_document` runs as a
background task: read each page with pypdf, cut the text into chunks at sentence ends,
embed title plus chunk, and add the chunks to the same vector store the seed docs live in.
The document is marked ready, or failed with a reason an admin can act on. The agent
needs no special case: PDF chunks come back from `search_docs` like any other chunk, just
with a page number.
"""

import io
import logging
import re
import textwrap
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import PurePosixPath
from typing import Protocol

from pypdf import PdfReader
from pypdf.errors import DependencyError, PyPdfError

from deskpilot.retrieval import Chunk, EmbedFn, VectorStore

logger = logging.getLogger(__name__)

CHUNK_CHARS = 900
# Embedding endpoints cap the inputs per request, and a long PDF can have hundreds.
EMBED_BATCH_SIZE = 64

PROCESSING, READY, FAILED = "processing", "ready", "failed"

# Shown to the admin in the table, so no technical detail and nothing from the exception.
UNREADABLE_REASON = "This file couldn't be read as a PDF. It may be damaged."
ENCRYPTED_REASON = (
    "This PDF is protected with a password or encryption. Save an unprotected copy and upload that."
)
NO_TEXT_REASON = "No text could be read from this PDF. It may be a scan of paper pages."
FAILED_REASON = "Something went wrong while adding this file. Try uploading it again."


class UnreadablePdf(Exception):
    """The PDF can't be used; the message is the reason to show the admin."""


@dataclass(frozen=True)
class KbDocument:
    id: str
    title: str
    filename: str
    status: str
    failure_reason: str | None
    page_count: int | None
    chunk_count: int | None
    size_bytes: int
    uploaded_at: datetime


class KbStore(Protocol):
    def create(self, title: str, filename: str, content: bytes) -> KbDocument: ...

    def list_documents(self) -> list[KbDocument]:
        """Newest first."""

    def get(self, doc_id: str) -> KbDocument | None: ...

    def get_file(self, doc_id: str) -> bytes | None: ...

    def mark_ready(self, doc_id: str, page_count: int, chunk_count: int) -> None: ...

    def mark_failed(self, doc_id: str, reason: str) -> None: ...

    def delete(self, doc_id: str) -> bool: ...

    def fail_unfinished(self, reason: str) -> None:
        """Marks every document still processing as failed (the server restarted)."""


class InMemoryKbStore:
    """Unit-test double for `PgKbStore`."""

    def __init__(self) -> None:
        self._docs: dict[str, KbDocument] = {}
        self._files: dict[str, bytes] = {}

    def create(self, title: str, filename: str, content: bytes) -> KbDocument:
        doc = KbDocument(
            id=str(uuid.uuid4()),
            title=title,
            filename=filename,
            status=PROCESSING,
            failure_reason=None,
            page_count=None,
            chunk_count=None,
            size_bytes=len(content),
            uploaded_at=datetime.now(timezone.utc),
        )
        self._docs[doc.id] = doc
        self._files[doc.id] = content
        return doc

    def list_documents(self) -> list[KbDocument]:
        return list(reversed(self._docs.values()))

    def get(self, doc_id: str) -> KbDocument | None:
        return self._docs.get(doc_id)

    def get_file(self, doc_id: str) -> bytes | None:
        return self._files.get(doc_id)

    def _update(self, doc_id: str, **changes) -> None:
        if doc_id in self._docs:
            self._docs[doc_id] = replace(self._docs[doc_id], **changes)

    def mark_ready(self, doc_id: str, page_count: int, chunk_count: int) -> None:
        self._update(
            doc_id,
            status=READY,
            failure_reason=None,
            page_count=page_count,
            chunk_count=chunk_count,
        )

    def mark_failed(self, doc_id: str, reason: str) -> None:
        self._update(doc_id, status=FAILED, failure_reason=reason)

    def delete(self, doc_id: str) -> bool:
        self._files.pop(doc_id, None)
        return self._docs.pop(doc_id, None) is not None

    def fail_unfinished(self, reason: str) -> None:
        for doc in list(self._docs.values()):
            if doc.status == PROCESSING:
                self.mark_failed(doc.id, reason)


def clean_filename(raw: str) -> str:
    """The name shown in the table and sent back in Content-Disposition: no folders, no
    control characters, at most 200 characters."""
    name = PurePosixPath(raw.replace("\\", "/")).name
    name = "".join(ch for ch in name if ch.isprintable())[:200].strip()
    return name or "document.pdf"


def title_from_filename(filename: str) -> str:
    stem = re.sub(r"\.pdf$", "", clean_filename(filename), flags=re.IGNORECASE)
    if " " not in stem:
        stem = re.sub(r"[-_]+", " ", stem)
    stem = stem.strip()
    return stem[:1].upper() + stem[1:] if stem else "Untitled document"


_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def chunk_text(text: str, max_chars: int = CHUNK_CHARS) -> list[str]:
    """Packs whole sentences into chunks of at most `max_chars`. A sentence that is longer
    than that by itself is cut at spaces (or mid-word if it has none)."""
    chunks: list[str] = []
    current = ""
    for sentence in _SENTENCE_END.split(" ".join(text.split())):
        if not sentence:
            continue
        for piece in textwrap.wrap(sentence, width=max_chars, break_on_hyphens=False):
            if current and len(current) + 1 + len(piece) > max_chars:
                chunks.append(current)
                current = piece
            else:
                current = f"{current} {piece}".strip()
    if current:
        chunks.append(current)
    return chunks


def extract_pages(data: bytes) -> list[str]:
    """The text of each page, in order (an empty string for a page with none), so a
    chunk's index in the list is its page number minus one."""
    try:
        reader = PdfReader(io.BytesIO(data))
        # Many PDFs are "encrypted" only to limit printing or editing and open with an
        # empty password; those read fine. A real password is the admin's to remove.
        if reader.is_encrypted and not reader.decrypt(""):
            raise UnreadablePdf(ENCRYPTED_REASON)
        pages = [page.extract_text() or "" for page in reader.pages]
    except UnreadablePdf:
        raise
    except DependencyError:  # AES encryption needs the optional `cryptography` package
        raise UnreadablePdf(ENCRYPTED_REASON) from None
    except (PyPdfError, ValueError, KeyError, TypeError, OSError, RecursionError):
        raise UnreadablePdf(UNREADABLE_REASON) from None
    if not any(page.strip() for page in pages):
        raise UnreadablePdf(NO_TEXT_REASON)
    return pages


def _embed_in_batches(embed_fn: EmbedFn, texts: Sequence[str]) -> list[list[float]]:
    embeddings: list[list[float]] = []
    for start in range(0, len(texts), EMBED_BATCH_SIZE):
        embeddings.extend(embed_fn(texts[start : start + EMBED_BATCH_SIZE]))
    return embeddings


def process_document(
    doc_id: str, kb_store: KbStore, vector_store: VectorStore, embed_fn: EmbedFn
) -> None:
    """Background task for one upload. Never raises: whatever goes wrong ends as a
    failed document with a plain reason (the details go to the log)."""
    doc = kb_store.get(doc_id)
    content = kb_store.get_file(doc_id)
    if doc is None or content is None:  # deleted before this got a turn
        return
    try:
        pages = extract_pages(content)
        chunks = [
            Chunk(
                id=f"{doc.id}-p{number}-{index}",
                doc_id=doc.id,
                doc_title=doc.title,
                text=text,
                page=number,
            )
            for number, page_text in enumerate(pages, start=1)
            for index, text in enumerate(chunk_text(page_text), start=1)
        ]
        embeddings = _embed_in_batches(embed_fn, [f"{doc.title}\n{c.text}" for c in chunks])
        vector_store.upsert(chunks, embeddings)
    except UnreadablePdf as problem:
        kb_store.mark_failed(doc_id, str(problem))
        return
    except Exception:
        logger.exception("could not add knowledge base document %s", doc_id)
        kb_store.mark_failed(doc_id, FAILED_REASON)
        return
    if kb_store.get(doc_id) is None:
        # Deleted while it was being processed: delete_doc already ran, so undo the upsert.
        vector_store.delete_doc(doc_id)
        return
    kb_store.mark_ready(doc_id, page_count=len(pages), chunk_count=len(chunks))
