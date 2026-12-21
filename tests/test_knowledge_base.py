import io
import logging
import unittest
from unittest.mock import patch

from pdfs import make_pdf
from pypdf import PdfReader, PdfWriter
from pypdf.errors import DependencyError

from deskpilot.knowledge_base import (
    EMBED_BATCH_SIZE,
    ENCRYPTED_REASON,
    FAILED_REASON,
    NO_TEXT_REASON,
    UNREADABLE_REASON,
    InMemoryKbStore,
    UnreadablePdf,
    chunk_text,
    clean_filename,
    extract_pages,
    process_document,
    title_from_filename,
)
from deskpilot.retrieval import InMemoryVectorStore

# pypdf logs a warning for every damaged file these tests feed it on purpose.
logging.getLogger("pypdf").setLevel(logging.CRITICAL)


def sentence(length: int) -> str:
    """A sentence of exactly `length` characters, full stop included."""
    return "x" * (length - 1) + "."


class TitleFromFilenameTests(unittest.TestCase):
    def test_dashes_and_underscores_become_spaces_and_the_first_letter_is_capitalised(self):
        self.assertEqual(title_from_filename("webhooks-guide.pdf"), "Webhooks guide")
        self.assertEqual(title_from_filename("data_regions_FAQ.PDF"), "Data regions FAQ")

    def test_a_name_that_already_has_spaces_is_left_alone(self):
        self.assertEqual(title_from_filename("Seat Limits Q&A.pdf"), "Seat Limits Q&A")

    def test_a_name_with_nothing_left_gets_a_placeholder(self):
        self.assertEqual(title_from_filename(".pdf"), "Untitled document")


class CleanFilenameTests(unittest.TestCase):
    def test_drops_folders_and_control_characters(self):
        self.assertEqual(clean_filename("../../etc/passwd.pdf"), "passwd.pdf")
        self.assertEqual(clean_filename("C:\\docs\\a\x00b.pdf"), "ab.pdf")

    def test_long_names_are_cut_and_empty_ones_replaced(self):
        self.assertEqual(len(clean_filename("a" * 500 + ".pdf")), 200)
        self.assertEqual(clean_filename("   "), "document.pdf")


class ChunkTextTests(unittest.TestCase):
    def test_nothing_to_chunk_gives_no_chunks(self):
        self.assertEqual(chunk_text(" \n\t "), [])

    def test_short_text_is_one_chunk_with_whitespace_collapsed(self):
        text = "One  sentence\nover two lines."

        self.assertEqual(chunk_text(text), ["One sentence over two lines."])

    def test_sentences_are_packed_up_to_the_limit_and_never_split(self):
        text = " ".join([sentence(400), sentence(400), sentence(400)])

        chunks = chunk_text(text, max_chars=900)

        self.assertEqual([len(c) for c in chunks], [801, 400])
        self.assertTrue(all(c.endswith(".") for c in chunks))

    def test_a_question_or_exclamation_mark_also_ends_a_sentence(self):
        chunks = chunk_text("Is it ready? Yes! Go.", max_chars=14)

        self.assertEqual(chunks, ["Is it ready?", "Yes! Go."])

    def test_a_single_sentence_longer_than_the_limit_is_cut_at_spaces(self):
        words = " ".join(["word"] * 50)  # 249 characters, no sentence end

        chunks = chunk_text(words, max_chars=100)

        self.assertTrue(all(len(c) <= 100 for c in chunks))
        self.assertEqual(" ".join(chunks), words)
        self.assertGreater(len(chunks), 1)

    def test_an_unbroken_run_longer_than_the_limit_is_cut_hard(self):
        chunks = chunk_text("z" * 250, max_chars=100)

        self.assertEqual([len(c) for c in chunks], [100, 100, 50])


class ExtractPagesTests(unittest.TestCase):
    def test_returns_the_text_of_each_page_in_order(self):
        pages = extract_pages(make_pdf("Alpha text.", "Beta text."))

        self.assertEqual(len(pages), 2)
        self.assertIn("Alpha text.", pages[0])
        self.assertIn("Beta text.", pages[1])

    def test_a_file_that_is_not_a_pdf_is_unreadable(self):
        with self.assertRaises(UnreadablePdf) as caught:
            extract_pages(b"%PDF-1.4 this is not really a pdf")

        self.assertEqual(str(caught.exception), UNREADABLE_REASON)

    def test_a_password_protected_pdf_says_so(self):
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=200)
        writer.encrypt("secret")
        out = io.BytesIO()
        writer.write(out)

        with self.assertRaises(UnreadablePdf) as caught:
            extract_pages(out.getvalue())

        self.assertEqual(str(caught.exception), ENCRYPTED_REASON)

    def test_a_pdf_encrypted_with_an_empty_user_password_is_still_read(self):
        # Common for PDFs that only restrict printing or editing.
        writer = PdfWriter(clone_from=PdfReader(io.BytesIO(make_pdf("Readable text."))))
        writer.encrypt("", owner_password="owner")
        out = io.BytesIO()
        writer.write(out)

        (page,) = extract_pages(out.getvalue())

        self.assertIn("Readable text.", page)

    def test_encryption_this_server_cannot_open_is_reported_as_protection(self):
        with patch.object(PdfReader, "decrypt", side_effect=DependencyError("needs cryptography")):
            writer = PdfWriter()
            writer.add_blank_page(width=200, height=200)
            writer.encrypt("secret")
            out = io.BytesIO()
            writer.write(out)

            with self.assertRaises(UnreadablePdf) as caught:
                extract_pages(out.getvalue())

        self.assertEqual(str(caught.exception), ENCRYPTED_REASON)

    def test_a_pdf_with_no_text_such_as_a_scan_says_so(self):
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=200)
        out = io.BytesIO()
        writer.write(out)

        with self.assertRaises(UnreadablePdf) as caught:
            extract_pages(out.getvalue())

        self.assertEqual(str(caught.exception), NO_TEXT_REASON)


class InMemoryKbStoreTests(unittest.TestCase):
    def setUp(self):
        self.store = InMemoryKbStore()

    def test_a_new_document_is_processing_and_keeps_its_file(self):
        doc = self.store.create("Guide", "guide.pdf", b"%PDF-bytes")

        self.assertEqual(
            (doc.title, doc.filename, doc.status), ("Guide", "guide.pdf", "processing")
        )
        self.assertEqual(doc.size_bytes, 10)
        self.assertIsNone(doc.failure_reason)
        self.assertEqual(self.store.get(doc.id), doc)
        self.assertEqual(self.store.get_file(doc.id), b"%PDF-bytes")

    def test_ids_are_unique(self):
        ids = {self.store.create("A", "a.pdf", b"x").id for _ in range(3)}

        self.assertEqual(len(ids), 3)

    def test_lists_newest_first(self):
        first = self.store.create("First", "1.pdf", b"x")
        second = self.store.create("Second", "2.pdf", b"x")

        self.assertEqual([d.id for d in self.store.list_documents()], [second.id, first.id])

    def test_mark_ready_and_mark_failed_update_the_document(self):
        a = self.store.create("A", "a.pdf", b"x")
        b = self.store.create("B", "b.pdf", b"x")

        self.store.mark_ready(a.id, page_count=3, chunk_count=7)
        self.store.mark_failed(b.id, "Broken.")

        ready, failed = self.store.get(a.id), self.store.get(b.id)
        self.assertEqual((ready.status, ready.page_count, ready.chunk_count), ("ready", 3, 7))
        self.assertEqual((failed.status, failed.failure_reason), ("failed", "Broken."))

    def test_delete_removes_the_document_and_its_file(self):
        doc = self.store.create("A", "a.pdf", b"x")

        self.assertTrue(self.store.delete(doc.id))

        self.assertIsNone(self.store.get(doc.id))
        self.assertIsNone(self.store.get_file(doc.id))
        self.assertFalse(self.store.delete(doc.id))

    def test_updating_a_document_that_is_gone_does_nothing(self):
        self.store.mark_ready("gone", 1, 1)
        self.store.mark_failed("gone", "x")

        self.assertEqual(self.store.list_documents(), [])

    def test_fail_unfinished_only_touches_documents_still_processing(self):
        done = self.store.create("Done", "d.pdf", b"x")
        self.store.mark_ready(done.id, 1, 1)
        stuck = self.store.create("Stuck", "s.pdf", b"x")

        self.store.fail_unfinished("Server restarted.")

        self.assertEqual(self.store.get(done.id).status, "ready")
        self.assertEqual(self.store.get(stuck.id).status, "failed")
        self.assertEqual(self.store.get(stuck.id).failure_reason, "Server restarted.")


class ProcessDocumentTests(unittest.TestCase):
    def setUp(self):
        self.kb = InMemoryKbStore()
        self.vectors = InMemoryVectorStore()
        self.embedded: list[list[str]] = []

    def embed(self, texts):
        self.embedded.append(list(texts))
        return [[1.0, 0.0] for _ in texts]

    def _upload(self, data, title="Webhooks guide"):
        return self.kb.create(title, "w.pdf", data)

    def _chunks(self, doc):
        return [r.chunk for r in self.vectors.search([1.0, 0.0], top_k=1000)]

    def test_reads_chunks_embeds_and_stores_the_pdf_then_marks_it_ready(self):
        doc = self._upload(make_pdf("Page one is here.", "Page two is here."))

        process_document(doc.id, self.kb, self.vectors, self.embed)

        chunks = sorted(self._chunks(doc), key=lambda c: c.page)
        self.assertEqual([c.page for c in chunks], [1, 2])
        self.assertTrue(all(c.doc_id == doc.id for c in chunks))
        self.assertTrue(all(c.doc_title == "Webhooks guide" for c in chunks))
        self.assertIn("Page one is here.", chunks[0].text)
        self.assertEqual(len({c.id for c in chunks}), 2)
        ready = self.kb.get(doc.id)
        self.assertEqual((ready.status, ready.page_count, ready.chunk_count), ("ready", 2, 2))

    def test_each_chunk_is_embedded_together_with_the_title(self):
        doc = self._upload(make_pdf("Only page."))

        process_document(doc.id, self.kb, self.vectors, self.embed)

        (batch,) = self.embedded
        self.assertEqual(len(batch), 1)
        self.assertTrue(batch[0].startswith("Webhooks guide\n"))
        self.assertIn("Only page.", batch[0])

    def test_page_numbers_follow_the_pdf_even_when_a_page_has_no_text(self):
        doc = self._upload(make_pdf("", "Text on the second page."))

        process_document(doc.id, self.kb, self.vectors, self.embed)

        (chunk,) = self._chunks(doc)
        self.assertEqual(chunk.page, 2)

    def test_many_chunks_are_embedded_in_batches(self):
        pages = [f"This is page number {n}." for n in range(EMBED_BATCH_SIZE + 5)]
        doc = self._upload(make_pdf(*pages))

        process_document(doc.id, self.kb, self.vectors, self.embed)

        self.assertEqual([len(b) for b in self.embedded], [EMBED_BATCH_SIZE, 5])
        self.assertEqual(self.kb.get(doc.id).chunk_count, EMBED_BATCH_SIZE + 5)

    def test_a_file_that_cannot_be_read_is_marked_failed_with_a_plain_reason(self):
        doc = self._upload(b"%PDF-1.4 not really")

        process_document(doc.id, self.kb, self.vectors, self.embed)

        failed = self.kb.get(doc.id)
        self.assertEqual((failed.status, failed.failure_reason), ("failed", UNREADABLE_REASON))
        self.assertEqual(self._chunks(doc), [])
        self.assertEqual(self.embedded, [])

    def test_an_embedding_error_is_marked_failed_and_stores_nothing(self):
        def broken_embed(texts):
            raise RuntimeError("openai is down: secret details")

        doc = self._upload(make_pdf("Some text."))

        with self.assertLogs("deskpilot.knowledge_base", level="ERROR"):
            process_document(doc.id, self.kb, self.vectors, broken_embed)

        failed = self.kb.get(doc.id)
        self.assertEqual((failed.status, failed.failure_reason), ("failed", FAILED_REASON))
        self.assertNotIn("secret", failed.failure_reason)
        self.assertEqual(self._chunks(doc), [])

    def test_a_document_deleted_before_the_task_runs_is_skipped(self):
        doc = self._upload(make_pdf("Some text."))
        self.kb.delete(doc.id)

        process_document(doc.id, self.kb, self.vectors, self.embed)

        self.assertEqual(self.embedded, [])

    def test_a_document_deleted_while_it_is_processing_leaves_no_chunks_behind(self):
        doc = self._upload(make_pdf("Some text."))

        def embed_then_get_deleted(texts):
            vectors = self.embed(texts)
            self.kb.delete(doc.id)
            return vectors

        process_document(doc.id, self.kb, self.vectors, embed_then_get_deleted)

        self.assertEqual(self._chunks(doc), [])
        self.assertIsNone(self.kb.get(doc.id))


if __name__ == "__main__":
    unittest.main()
