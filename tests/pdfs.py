"""PDFs for tests, made by the same writer that produces docs/sample-pdfs/."""

import importlib.util
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "make_sample_pdfs.py"
_spec = importlib.util.spec_from_file_location("make_sample_pdfs", _SCRIPT)
make_sample_pdfs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(make_sample_pdfs)


def make_pdf(*pages: str) -> bytes:
    """One page per argument, each holding that text as a single paragraph."""
    return make_sample_pdfs.build_pdf([[("p", text)] for text in pages])
