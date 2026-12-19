import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

from pypdf import PdfWriter

from rag import config
from rag.assistant import build_assistant
from rag.documents import load_documents
from rag.uploads import MAX_BYTES, MAX_WORDS, UploadError, make_document, read_text, save


def pdf(text: str = "", pages: int = 1) -> bytes:
    """Build a small valid PDF by hand, so the tests need no PDF-writing library."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    kids = " ".join(f"{5 + n} 0 R" for n in range(pages))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {pages} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
    ] + [
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 3 0 R >> >> >>"
    ] * pages
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (
        len(objects) + 1, xref,
    )


def encrypted_pdf() -> bytes:
    writer = PdfWriter(clone_from=BytesIO(pdf("Secret")))
    writer.encrypt("password", algorithm="RC4-128")
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


class UploadTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_reads_pdf_markdown_and_text(self):
        self.assertEqual(read_text(pdf("Gift of 15,000 rupees")), "Gift of 15,000 rupees")
        self.assertEqual(read_text(b"\xef\xbb\xbf# Title\r\nText"), "# Title\nText")

    def test_bad_files_are_rejected(self):
        bad = {
            "empty": b"",
            "image": b"\x89PNG\r\n\x1a\n\x00\xff",
            "zeros": b"abc\0def",
            "too large": b"a" * (MAX_BYTES + 1),
            "too many words": b"a " * (MAX_WORDS + 1),
            "damaged pdf": b"%PDF-1.4 nothing here",
            "cut pdf": pdf("Text")[:200],
            "scanned pdf": pdf(""),
            "long pdf": pdf("Text", pages=101),
            "encrypted pdf": encrypted_pdf(),
        }
        for name, data in bad.items():
            with self.subTest(name), self.assertRaises(UploadError):
                read_text(data)

    def test_roles_inside_the_file_are_ignored(self):
        data = b"---\ntitle: Open\nallowed_roles: employee\n---\nSecret text"
        doc = make_document("Closed", ["hr"], data)
        self.assertEqual((doc.allowed_roles, doc.text), ({"hr"}, "Secret text"))

    def test_title_cannot_change_the_roles(self):
        for title in (
            "Pay\nallowed_roles: employee", "Pay\x85allowed_roles: employee",
            "Pay\u2028allowed_roles: employee", "Pay\x1callowed_roles: employee", "Pay ---",
            "Pay: allowed_roles: employee",
        ):
            with self.subTest(title=title):
                save(make_document(title, ["hr"], b"Text"), self.folder)
        for doc in load_documents(self.folder):
            self.assertEqual(doc.allowed_roles, {"hr"})

    def test_title_cannot_leave_the_folder(self):
        doc = make_document("../../hr/salary-bands", ["employee"], b"Text")
        self.assertEqual(doc.source, "uploads/hr-salary-bands.md")

    def test_upload_survives_a_restart_and_picks_its_agent(self):
        doc = make_document("Wedding Gift", ["hr"], b"The wedding gift is 15,000 rupees.")
        self.assertEqual(doc.department, "hr")
        self.assertEqual(make_document("Gift", ["hr", "finance"], b"x").department, "company")
        self.assertFalse(save(doc, self.folder))
        self.assertTrue(save(doc, self.folder))
        self.assertEqual(load_documents(self.folder, prefix="uploads/"), [doc])

        config.GEMINI_API_KEY = ""
        assistant = build_assistant(self.folder)
        answer = assistant.ask("How much is the wedding gift?", "hr").answer
        self.assertEqual(answer.citations, [doc.source])

    def test_questions_work_while_documents_are_added(self):
        config.GEMINI_API_KEY = ""
        assistant = build_assistant(self.folder)
        doc = make_document("Wedding Gift", ["hr"], b"The wedding gift is 15,000 rupees. " * 200)
        with ThreadPoolExecutor(8) as pool:
            adds = [pool.submit(assistant.add, doc) for _ in range(5)]
            asks = [
                pool.submit(assistant.index.search, "How much is the wedding gift?", role, 5, "hybrid")
                for role in ("employee", "hr") * 40
            ]
            for add in adds:
                add.result()
            results = [ask.result() for ask in asks]
        for passages in results[::2]:
            self.assertNotIn(doc.source, [p.source for p in passages])
        self.assertEqual(assistant.index.search("wedding gift", "hr")[0].source, doc.source)


if __name__ == "__main__":
    unittest.main()
