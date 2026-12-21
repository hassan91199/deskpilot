import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pdfs import make_pdf, make_sample_pdfs
from pypdf import PdfReader

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "docs" / "sample-pdfs"


def _pages(data: bytes) -> list[str]:
    return [page.extract_text() for page in PdfReader(io.BytesIO(data)).pages]


class BuildPdfTests(unittest.TestCase):
    def test_makes_a_pdf_with_one_page_per_entry_and_readable_text(self):
        data = make_pdf("First page text.", "Second page (with brackets) and a \\ slash.")

        self.assertTrue(data.startswith(b"%PDF-"))
        pages = _pages(data)
        self.assertEqual(len(pages), 2)
        self.assertIn("First page text.", pages[0])
        self.assertIn("Second page (with brackets) and a \\ slash.", pages[1])

    def test_long_paragraphs_wrap_and_every_page_gets_a_footer(self):
        data = make_sample_pdfs.build_pdf([[("p", "word " * 80)], [("h1", "Two")]], "My title")

        pages = _pages(data)
        self.assertIn("My title - page 1 of 2", pages[0])
        self.assertIn("My title - page 2 of 2", pages[1])
        self.assertEqual(" ".join(pages[0].split()).count("word"), 80)

    def test_without_a_footer_title_the_pages_hold_only_their_text(self):
        self.assertEqual(_pages(make_pdf("Hello.")), ["Hello."])


class SamplePdfTests(unittest.TestCase):
    def test_the_committed_samples_match_the_generator(self):
        with tempfile.TemporaryDirectory() as out:
            with contextlib.redirect_stdout(io.StringIO()):
                make_sample_pdfs.main(["make_sample_pdfs.py", out])
            made = sorted(p.name for p in Path(out).iterdir())
            self.assertEqual(made, sorted(p.name for p in SAMPLE_DIR.glob("*.pdf")))
            for name in made:
                self.assertEqual((Path(out) / name).read_bytes(), (SAMPLE_DIR / name).read_bytes())

    def test_page_counts_and_the_signature_steps_are_on_page_two_of_the_webhooks_guide(self):
        def page_count(name):
            return len(_pages((SAMPLE_DIR / name).read_bytes()))

        self.assertEqual(page_count("webhooks-guide.pdf"), 3)
        self.assertEqual(page_count("uptime-and-service-credit-policy.pdf"), 2)
        self.assertEqual(page_count("data-regions-faq.pdf"), 2)

        pages = _pages((SAMPLE_DIR / "webhooks-guide.pdf").read_bytes())
        hits = [i + 1 for i, text in enumerate(pages) if "HMAC-SHA256" in text]
        self.assertEqual(hits, [2])

    def test_without_an_argument_it_writes_to_the_default_directory(self):
        with tempfile.TemporaryDirectory() as out:
            with (
                patch.object(make_sample_pdfs, "DEFAULT_OUT_DIR", Path(out)),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                make_sample_pdfs.main(["make_sample_pdfs.py"])

            self.assertEqual(len(list(Path(out).glob("*.pdf"))), 3)


if __name__ == "__main__":
    unittest.main()
