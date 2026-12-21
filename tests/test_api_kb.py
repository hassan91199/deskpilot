import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from pdfs import make_pdf
from test_api import ApiTestCase, _parse_sse

from deskpilot.agent import AssistantMessage, ToolCall
from deskpilot.api import app
from deskpilot.auth import ADMIN

PDF = {"Content-Type": "application/pdf"}
ORIGIN = "http://localhost:3001"
GUIDE = make_pdf(
    "Webhooks overview. Acme Cloud posts events to your server.",
    "Check the HMAC-SHA256 signature in the Acme-Signature header.",
)


class KbTestCase(ApiTestCase):
    def setUp(self):
        super().setUp()
        self.admin = TestClient(app)
        self.login(self.admin, "admin@acme.example", ADMIN)

    def upload(self, data=GUIDE, filename="webhooks-guide.pdf", client=None, **kwargs):
        headers = {**PDF, **kwargs.pop("headers", {})}
        return (client or self.admin).post(
            "/admin/docs", params={"filename": filename}, content=data, headers=headers, **kwargs
        )


class KbAccessTests(KbTestCase):
    def test_every_route_refuses_visitors_and_customers(self):
        doc_id = self.upload().json()["id"]
        routes = [
            ("get", "/admin/docs"),
            ("post", "/admin/docs?filename=a.pdf"),
            ("get", f"/admin/docs/{doc_id}/file"),
            ("delete", f"/admin/docs/{doc_id}"),
        ]
        for method, path in routes:
            for client in (TestClient(app), self.client):  # a visitor, a signed-in customer
                response = getattr(client, method)(path)
                self.assertEqual(response.status_code, 401, (method, path))

        self.assertEqual(len(self.kb_store.list_documents()), 1)


class KbUploadTests(KbTestCase):
    def test_accepts_the_pdf_and_answers_before_it_is_processed(self):
        response = self.upload()

        self.assertEqual(response.status_code, 202)
        doc = response.json()
        self.assertEqual(doc["title"], "Webhooks guide")
        self.assertEqual(doc["filename"], "webhooks-guide.pdf")
        self.assertEqual(doc["status"], "processing")
        self.assertEqual(doc["size_bytes"], len(GUIDE))
        self.assertIsNone(doc["failure_reason"])

    def test_the_background_task_makes_it_searchable_and_marks_it_ready(self):
        doc_id = self.upload().json()["id"]

        (row,) = self.admin.get("/admin/docs").json()

        self.assertEqual(row["id"], doc_id)
        self.assertEqual((row["status"], row["page_count"], row["chunk_count"]), ("ready", 2, 2))
        chunks = [r.chunk for r in self.vector_store.search([1.0, 0.0], top_k=10)]
        pdf_chunks = sorted((c for c in chunks if c.doc_id == doc_id), key=lambda c: c.page)
        self.assertEqual([c.page for c in pdf_chunks], [1, 2])
        self.assertIn("HMAC-SHA256", pdf_chunks[1].text)

    def test_a_file_that_is_not_readable_ends_up_failed_with_its_reason(self):
        self.upload(b"%PDF-1.4 but not really")

        (row,) = self.admin.get("/admin/docs").json()

        self.assertEqual(row["status"], "failed")
        self.assertIn("couldn't be read", row["failure_reason"])

    def test_a_missing_filename_is_rejected(self):
        response = self.admin.post("/admin/docs", content=GUIDE, headers=PDF)

        self.assertEqual(response.status_code, 422)

    def test_the_filename_is_cleaned_before_it_is_kept(self):
        doc = self.upload(filename="../../secret/Annual_report.pdf").json()

        self.assertEqual((doc["filename"], doc["title"]), ("Annual_report.pdf", "Annual report"))

    def test_only_pdf_content_is_accepted(self):
        for headers in ({"Content-Type": "application/json"}, {"Content-Type": "text/plain"}):
            response = self.admin.post(
                "/admin/docs", params={"filename": "a.pdf"}, content=GUIDE, headers=headers
            )
            self.assertEqual(response.status_code, 415)
        no_type = self.admin.post(
            "/admin/docs",
            params={"filename": "a.pdf"},
            content=b"%PDF-1.4",
            headers={"Content-Type": ""},
        )
        self.assertEqual(no_type.status_code, 415)
        self.assertEqual(self.kb_store.list_documents(), [])

    def test_a_content_type_with_parameters_or_capitals_is_still_pdf(self):
        response = self.upload(headers={"Content-Type": "Application/PDF; charset=binary"})

        self.assertEqual(response.status_code, 202)

    def test_a_body_that_does_not_start_with_the_pdf_marker_is_rejected(self):
        for body in (b"<html>not a pdf</html>", b"", b" %PDF-1.4"):
            response = self.upload(body)
            self.assertEqual(response.status_code, 400, body)

        self.assertEqual(self.kb_store.list_documents(), [])

    def test_a_declared_size_over_the_limit_is_refused(self):
        with patch("deskpilot.api.MAX_UPLOAD_BYTES", 100):
            response = self.upload(b"%PDF-" + b"x" * 200)

        self.assertEqual(response.status_code, 413)
        self.assertEqual(self.kb_store.list_documents(), [])

    def test_a_body_that_turns_out_bigger_than_the_limit_is_refused_even_without_a_size(self):
        def in_pieces():
            yield b"%PDF-"
            for _ in range(5):
                yield b"x" * 40

        with patch("deskpilot.api.MAX_UPLOAD_BYTES", 100):
            response = self.upload(in_pieces())  # sent chunked, so no Content-Length

        self.assertEqual(response.status_code, 413)
        self.assertEqual(self.kb_store.list_documents(), [])

    def test_a_file_exactly_at_the_limit_is_accepted(self):
        with patch("deskpilot.api.MAX_UPLOAD_BYTES", 100):
            response = self.upload(b"%PDF-" + b"x" * 95)

        self.assertEqual(response.status_code, 202)

    def test_the_limit_is_ten_megabytes(self):
        from deskpilot.api import MAX_UPLOAD_BYTES

        self.assertEqual(MAX_UPLOAD_BYTES, 10 * 1024 * 1024)

    def test_a_request_from_another_site_is_refused(self):
        response = self.upload(headers={"Origin": "https://evil.example"})

        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.kb_store.list_documents(), [])

    def test_a_request_from_our_frontend_is_accepted(self):
        self.assertEqual(self.upload(headers={"Origin": ORIGIN}).status_code, 202)


class KbListTests(KbTestCase):
    def test_lists_newest_first_with_what_the_table_shows(self):
        first = self.upload(filename="first.pdf").json()["id"]
        second = self.upload(filename="second.pdf").json()["id"]

        rows = self.admin.get("/admin/docs").json()

        self.assertEqual([r["id"] for r in rows], [second, first])
        self.assertEqual(
            set(rows[0]),
            {
                "id", "title", "filename", "status", "failure_reason", "page_count",
                "chunk_count", "size_bytes", "uploaded_at",
            },
        )  # fmt: skip

    def test_an_empty_knowledge_base_lists_nothing(self):
        self.assertEqual(self.admin.get("/admin/docs").json(), [])


class KbFileTests(KbTestCase):
    def test_serves_the_original_pdf(self):
        doc_id = self.upload().json()["id"]

        response = self.admin.get(f"/admin/docs/{doc_id}/file")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, GUIDE)
        self.assertEqual(response.headers["content-type"], "application/pdf")
        self.assertEqual(
            response.headers["content-disposition"], "inline; filename*=UTF-8''webhooks-guide.pdf"
        )
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")

    def test_a_filename_with_spaces_and_accents_is_encoded(self):
        doc_id = self.upload(filename="Récap trimestre.pdf").json()["id"]

        response = self.admin.get(f"/admin/docs/{doc_id}/file")

        self.assertEqual(
            response.headers["content-disposition"],
            "inline; filename*=UTF-8''R%C3%A9cap%20trimestre.pdf",
        )

    def test_an_unknown_id_is_404_and_a_malformed_one_is_422(self):
        self.assertEqual(
            self.admin.get("/admin/docs/0b6a4f0e-4c1d-4c84-9a52-000000000000/file").status_code, 404
        )
        self.assertEqual(self.admin.get("/admin/docs/nope/file").status_code, 422)


class KbDeleteTests(KbTestCase):
    def test_removes_the_document_its_file_and_its_chunks_but_not_other_docs(self):
        doc_id = self.upload().json()["id"]

        response = self.admin.delete(f"/admin/docs/{doc_id}")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.admin.get("/admin/docs").json(), [])
        self.assertEqual(self.admin.get(f"/admin/docs/{doc_id}/file").status_code, 404)
        remaining = {r.chunk.doc_id for r in self.vector_store.search([1.0, 0.0], top_k=10)}
        self.assertEqual(remaining, {"rotating-an-api-key"})

    def test_an_unknown_id_is_404_and_a_malformed_one_is_422(self):
        self.assertEqual(
            self.admin.delete("/admin/docs/0b6a4f0e-4c1d-4c84-9a52-000000000000").status_code, 404
        )
        self.assertEqual(self.admin.delete("/admin/docs/nope").status_code, 422)

    def test_a_request_from_another_site_is_refused_and_deletes_nothing(self):
        doc_id = self.upload().json()["id"]

        response = self.admin.delete(
            f"/admin/docs/{doc_id}", headers={"Origin": "https://evil.example"}
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(len(self.admin.get("/admin/docs").json()), 1)


class KbChatTests(KbTestCase):
    def _ask(self, question):
        self._use_chat_fn(
            [
                AssistantMessage(
                    content=None,
                    tool_calls=[ToolCall(id="c1", name="search_docs", arguments={"query": "q"})],
                ),
                AssistantMessage(content="Check the HMAC.\nUsed: Webhooks guide", tool_calls=[]),
            ]
        )
        response = self.client.post("/chat", json={"query": question})
        return json.loads(_parse_sse(response.text)[-1][1])

    def test_a_customer_answer_cites_the_uploaded_pdf_and_its_pages(self):
        self.upload()

        final = self._ask("How do I verify a webhook signature?")

        (source,) = [s for s in final["sources"] if s["doc_title"] == "Webhooks guide"]
        self.assertEqual(source["pages"], [1, 2])
        self.assertEqual(final["reply"], "Check the HMAC.")  # the UI draws the sources as chips

    def test_after_the_document_is_deleted_the_answer_no_longer_cites_it(self):
        doc_id = self.upload().json()["id"]
        self.admin.delete(f"/admin/docs/{doc_id}")

        final = self._ask("How do I verify a webhook signature?")

        self.assertNotIn("Webhooks guide", [s["doc_title"] for s in final["sources"]])


if __name__ == "__main__":
    unittest.main()
