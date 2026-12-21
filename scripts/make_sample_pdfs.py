"""Writes the sample PDFs in docs/sample-pdfs/ for trying the knowledge base.

Plain Python, no third-party packages: a PDF is a short text format, and these pages
only need headings, paragraphs and a few code lines. The topics are made up for the
fictional Acme Cloud and are deliberately absent from the seed docs, so asking about
them before an upload gets "no confident match" and asking after it gets an answer
that cites the page.

Usage: python scripts/make_sample_pdfs.py [output directory]

The output has no timestamps, so running this twice gives byte-identical files.
`build_pdf` is also what the tests use to make PDFs.
"""

import sys
import textwrap
from pathlib import Path

PAGE_WIDTH, PAGE_HEIGHT = 595, 842  # A4 in points
MARGIN = 50
# (font resource, size, characters per line, line height, space before)
STYLES = {
    "h1": ("F2", 20, 52, 28, 0),
    "h2": ("F2", 13, 74, 20, 10),
    "p": ("F1", 11, 90, 15, 6),
    "code": ("F3", 9, 86, 12, 6),
}
FOOTER_Y = 30


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _page_stream(blocks: list[tuple[str, str]], footer: str | None) -> bytes:
    y = PAGE_HEIGHT - MARGIN
    ops = []
    for style, text in blocks:
        font, size, width, leading, before = STYLES[style]
        y -= before
        for line in textwrap.wrap(text, width=width, break_long_words=True) or [""]:
            y -= leading
            ops.append(f"BT /{font} {size} Tf {MARGIN} {y} Td ({_escape(line)}) Tj ET")
    if footer is not None:
        ops.append(f"BT /F1 9 Tf {MARGIN} {FOOTER_Y} Td ({_escape(footer)}) Tj ET")
    return "\n".join(ops).encode("latin-1")


def build_pdf(pages: list[list[tuple[str, str]]], footer_title: str | None = None) -> bytes:
    """One PDF page per entry; a page is a list of (style, text) blocks, where style is
    one of "h1", "h2", "p" or "code". With a footer title, every page gets a
    "title - page N of M" footer; without one, the pages hold only their blocks."""
    # Objects 1-3 are the catalog, the page tree and the fonts; each page then takes two
    # (the page and its content stream).
    objects: dict[int, bytes] = {}
    first_page_obj = 7
    page_refs = []
    for index, blocks in enumerate(pages):
        page_obj = first_page_obj + 2 * index
        content_obj = page_obj + 1
        footer = None
        if footer_title is not None:
            footer = f"{footer_title} - page {index + 1} of {len(pages)}"
        stream = _page_stream(blocks, footer)
        objects[content_obj] = b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream"
        objects[page_obj] = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_WIDTH} {PAGE_HEIGHT}] "
            f"/Resources << /Font << /F1 4 0 R /F2 5 0 R /F3 6 0 R >> >> "
            f"/Contents {content_obj} 0 R >>"
        ).encode()
        page_refs.append(f"{page_obj} 0 R")
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = f"<< /Type /Pages /Kids [{' '.join(page_refs)}] /Count {len(pages)} >>".encode()
    objects[3] = b"<< >>"
    for number, name in ((4, "Helvetica"), (5, "Helvetica-Bold"), (6, "Courier")):
        objects[number] = f"<< /Type /Font /Subtype /Type1 /BaseFont /{name} >>".encode()

    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for number in sorted(objects):
        offsets[number] = len(out)
        out += b"%d 0 obj\n" % number + objects[number] + b"\nendobj\n"
    xref_at = len(out)
    size = max(objects) + 1
    out += b"xref\n0 %d\n0000000000 65535 f \n" % size
    for number in range(1, size):
        out += b"%010d 00000 n \n" % offsets[number]
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (size, xref_at)
    return bytes(out)


WEBHOOKS_GUIDE = [
    [
        ("h1", "Webhooks guide"),
        ("h2", "What webhooks do"),
        (
            "p",
            "Acme Cloud sends a webhook to your server whenever something happens in your "
            "workspace, so you do not have to poll the API. Typical events are "
            "project.created, invoice.paid, member.invited and export.completed. Each "
            "event arrives as an HTTPS POST with a JSON body.",
        ),
        ("h2", "Adding an endpoint"),
        (
            "p",
            "Go to Settings > Developers > Webhooks and choose Add Endpoint. Enter the "
            "public HTTPS URL that should receive events and tick the event types you "
            "want. A workspace can have up to 20 endpoints. Plain HTTP URLs are rejected.",
        ),
        ("h2", "What a delivery looks like"),
        (
            "p",
            "Every delivery carries three headers: Acme-Event with the event type, "
            "Acme-Delivery-Id with a unique id for the delivery, and Acme-Timestamp with "
            "the Unix time the delivery was created. The body is a JSON object with the "
            "event type, the time it happened and a data object describing the resource.",
        ),
        ("code", '{"type": "invoice.paid", "created": 1767225600, "data": {"id": "inv_123"}}'),
    ],
    [
        ("h1", "Verifying webhook signatures"),
        (
            "p",
            "Anyone who knows your endpoint URL can post to it, so check that each request "
            "really came from Acme Cloud before you act on it. Acme Cloud signs every "
            "delivery with the endpoint's signing secret. The secret starts with whsec_ and "
            "is shown once, when you create the endpoint.",
        ),
        ("h2", "How to verify a webhook signature"),
        ("p", "1. Read the Acme-Timestamp and Acme-Signature headers."),
        (
            "p",
            "2. Build the signed payload by joining the timestamp, a full stop and the raw "
            "request body, exactly as received.",
        ),
        (
            "p",
            "3. Compute an HMAC-SHA256 of that payload with your signing secret and hex-encode it.",
        ),
        (
            "p",
            "4. Compare your result with the Acme-Signature header using a constant-time "
            "comparison.",
        ),
        (
            "p",
            "5. Reject the request if the timestamp is more than 5 minutes old, which stops "
            "replayed deliveries.",
        ),
        ("code", "payload = timestamp + '.' + raw_body"),
        ("code", "expected = hmac.new(secret, payload, hashlib.sha256).hexdigest()"),
        ("code", "ok = hmac.compare_digest(expected, signature_header)"),
        (
            "p",
            "Use the raw body bytes for the signature check. If you parse the JSON and "
            "serialise it again, the bytes can change and the signature will not match.",
        ),
    ],
    [
        ("h1", "Retries and troubleshooting"),
        ("h2", "Responding to a delivery"),
        (
            "p",
            "Return any 2xx status within 10 seconds to confirm a delivery. Do the slow "
            "work after you respond, for example by putting the event on a queue.",
        ),
        ("h2", "Retries"),
        (
            "p",
            "If your endpoint times out or returns anything other than 2xx, Acme Cloud "
            "retries up to 8 times over 24 hours, with a longer wait after each attempt. "
            "After 8 failed attempts in a row the endpoint is switched off and the workspace "
            "owner gets an email. Turn it back on from the endpoint's page once it is fixed.",
        ),
        ("h2", "Duplicates and replays"),
        (
            "p",
            "A delivery can arrive more than once, so use the Acme-Delivery-Id header to "
            "skip events you have already handled. The Deliveries tab keeps 30 days of "
            "history, and you can resend any delivery from there. Send test event on an "
            "endpoint's page posts a sample payload so you can check your handler.",
        ),
    ],
]

UPTIME_POLICY = [
    [
        ("h1", "Uptime and service credit policy"),
        ("h2", "Our uptime commitment"),
        (
            "p",
            "Acme Cloud commits to 99.9% monthly uptime for the Pro plan and 99.95% monthly "
            "uptime for the Enterprise plan. The Free and Starter plans have no uptime "
            "commitment. Uptime is the share of minutes in a calendar month in which the "
            "API and the web app both answer requests normally, measured by our external "
            "monitors every minute.",
        ),
        ("h2", "What does not count as downtime"),
        (
            "p",
            "Scheduled maintenance does not count, as long as we announce it at least 72 "
            "hours ahead and it lasts no more than 4 hours in a month. Problems caused by "
            "your own network, your own code or a third-party service you connect to do "
            "not count either. Neither do outages caused by events outside our control, "
            "such as a failure of the public internet.",
        ),
        ("h2", "Where to check status"),
        (
            "p",
            "Live and past incidents are listed on the Acme Cloud status page. Subscribe "
            "by email from that page to hear about incidents as they happen.",
        ),
    ],
    [
        ("h1", "Service credits"),
        ("h2", "How much you get back"),
        (
            "p",
            "If monthly uptime falls below your plan's commitment, you are owed a service "
            "credit as a percentage of that month's fee. Uptime of at least 99.0% but below "
            "the commitment earns a 10% credit. Uptime of at least 95.0% but below 99.0% "
            "earns a 25% credit. Uptime below 95.0% earns a 50% credit. Credits never "
            "exceed 50% of one month's fee.",
        ),
        ("h2", "How to claim a credit"),
        (
            "p",
            "Open a support ticket within 30 days of the end of the affected month and "
            "name the dates and times you saw the problem. We check them against our "
            "monitors and reply within 5 business days. Approved credits are taken off "
            "your next invoice. They are not paid out as cash and they do not carry over "
            "if you cancel.",
        ),
    ],
]

DATA_REGIONS_FAQ = [
    [
        ("h1", "Data regions FAQ"),
        ("h2", "Which regions can I choose?"),
        (
            "p",
            "Acme Cloud runs in three regions: US-East in Virginia, EU-West in Ireland and "
            "AP-Southeast in Singapore. You pick one when you create a workspace and it "
            "shows on the workspace's General settings page. Enterprise workspaces can add "
            "a second region for a separate team.",
        ),
        ("h2", "What stays inside my region?"),
        (
            "p",
            "Your files, database records, search indexes and backups are stored only in "
            "the region you chose. Requests from anywhere in the world reach the nearest "
            "edge location, which ends the TLS connection and forwards the request to your "
            "region without storing it.",
        ),
    ],
    [
        ("h1", "More about regions"),
        ("h2", "Can I move my workspace to another region?"),
        (
            "p",
            "Yes. Open a support ticket and name the region you want. A move takes about 5 "
            "business days to schedule and the workspace is read-only for up to 2 hours "
            "while the data is copied. The old copy is deleted 7 days after the move.",
        ),
        ("h2", "Where are billing records and logs kept?"),
        (
            "p",
            "Invoices and payment records are always processed in US-East, whatever region "
            "your workspace is in. Operational logs, which hold request metadata but never "
            "file contents, stay in your region and are deleted after 30 days.",
        ),
    ],
]

SAMPLES = {
    "webhooks-guide.pdf": (WEBHOOKS_GUIDE, "Acme Cloud Webhooks guide"),
    "uptime-and-service-credit-policy.pdf": (UPTIME_POLICY, "Acme Cloud Uptime policy"),
    "data-regions-faq.pdf": (DATA_REGIONS_FAQ, "Acme Cloud Data regions FAQ"),
}


DEFAULT_OUT_DIR = Path(__file__).resolve().parent.parent / "docs" / "sample-pdfs"


def main(argv: list[str]) -> None:
    out_dir = Path(argv[1]) if len(argv) > 1 else DEFAULT_OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, (pages, footer) in SAMPLES.items():
        (out_dir / name).write_bytes(build_pdf(pages, footer))
        print(f"wrote {out_dir / name}")


if __name__ == "__main__":
    main(sys.argv)
