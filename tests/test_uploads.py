import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from pypdf import PdfWriter

from rag import config
from rag.assistant import build_assistant
from rag.documents import UploadError, load_documents
from rag.images import GeminiPictureReader, LocalPictureReader
from rag.uploads import MAX_BYTES, MAX_WORDS, make_document, read_file, save
from tests import files
from tests.files import IN_PICTURE, TEXT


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


class ReadFileTests(unittest.TestCase):
    """Real files, real text recognition, and a real separate process."""

    @classmethod
    def setUpClass(cls):
        cls.reader = LocalPictureReader()

    def read(self, data):
        return read_file(data, self.reader)

    def test_text_files(self):
        self.assertEqual(self.read(pdf("Gift of 15,000 rupees")).text, "Gift of 15,000 rupees")
        self.assertEqual(self.read(b"\xef\xbb\xbf# Title\r\nText").text, "# Title\nText")
        self.assertEqual(self.read(b"Benefit,Amount\nGym,2500").text, "Benefit,Amount\nGym,2500")
        page = b"<!DOCTYPE html><title>T</title><script>bad()</script><p>One <b>two</b></p><p>Three"
        self.assertEqual(self.read(page).text, "T\nOne two\nThree")

    def test_office_files(self):
        text = self.read(files.word()).text
        self.assertEqual(text.split("\n\n"), [TEXT, "Pool | Free on Fridays", "The last paragraph."])
        self.assertEqual(self.read(files.powerpoint()).text, f"{TEXT}\n\nA speaker note.")
        self.assertEqual(
            self.read(files.excel()).text,
            "Sheet Benefits. Columns: Benefit, Amount.\n\nBenefit: Gym; Amount: 2500.\n\n"
            "Benefit: Phone; Amount: 800.",
        )

    def test_pictures_and_scans(self):
        for kind in ("PNG", "JPEG", "WEBP", "GIF", "BMP", "TIFF"):
            with self.subTest(kind):
                self.assertEqual(self.read(files.picture(kind=kind)).text, IN_PICTURE)
        self.assertIn(IN_PICTURE, self.read(files.scanned_pdf()).text)

    def test_pictures_inside_documents_are_read_in_order(self):
        content = self.read(files.word(files.picture(), files.photo()))
        parts = content.text.split("\n\n")
        self.assertEqual(parts[-2:], [IN_PICTURE, "The last paragraph."])
        self.assertEqual((content.pictures, content.unread), (1, 1))
        self.assertIn(IN_PICTURE, self.read(files.powerpoint(files.picture())).text)

    def test_a_repeated_logo_is_read_once(self):
        self.assertEqual(self.read(files.word(*[files.picture()] * 25)).pictures, 1)

    def test_bad_files_are_explained(self):
        many = [files.picture(str(n), size=(200, 200)) for n in range(21)]
        bad = {
            "empty": (b"", "no text"),
            "photo without writing": (files.photo(), "Gemini"),
            "unknown type": (b"\x00\x01\xff\xfe", "Use a PDF"),
            "zip": (files.zip_bomb(), "unpacked"),
            "old office file": (b"\xd0\xcf\x11\xe0\xa1\xb1", "old Office"),
            "iphone photo": (b"\0\0\0\x18ftypheic", "JPEG"),
            "too large": (b"a" * (MAX_BYTES + 1), "20 MB"),
            "too many words": (b"a " * (MAX_WORDS + 1), "words"),
            "too many pictures": (files.word(*many), "20 pictures"),
            "giant picture": (files.picture("", size=(8000, 7000)), "50 megapixels"),
            "giant picture in a file": (
                files.word(files.picture("", size=(8000, 7000))), "50 megapixels",
            ),
            "damaged pdf": (b"%PDF-1.4 nothing here", "damaged"),
            "damaged word file": (files.word()[:3000], "damaged"),
            "damaged picture": (files.picture()[:400], "damaged"),
            "long pdf": (pdf("Text", pages=101), "100 pages"),
            "encrypted pdf": (encrypted_pdf(), "password"),
        }
        for name, (data, message) in bad.items():
            with self.subTest(name), self.assertRaisesRegex(UploadError, message):
                self.read(data)

    def test_the_file_process_is_limited(self):
        with patch("rag.uploads.subprocess.run") as run:
            run.side_effect = subprocess.TimeoutExpired("extract", 60)
            with self.assertRaisesRegex(UploadError, "too long"):
                self.read(b"text")
        # It gets a time limit, and none of our secrets.
        self.assertEqual((run.call_args.kwargs["env"], run.call_args.kwargs["timeout"]), ({}, 60))

    def test_roles_inside_the_file_are_ignored(self):
        content = self.read(b"---\ntitle: Open\nallowed_roles: employee\n---\nSecret text")
        self.assertEqual(content.text, "Secret text")

    def test_gemini_gets_the_picture_and_the_prompt(self):
        sent = {}

        def generate_content(**kwargs):
            sent.update(kwargs)
            return SimpleNamespace(text=" A bar chart. ")

        client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
        content = read_file(files.photo(), GeminiPictureReader(client))
        self.assertEqual((content.text, content.pictures), ("A bar chart.", 1))
        self.assertEqual(sent["contents"][0].inline_data.mime_type, "image/jpeg")


class UploadTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_title_cannot_change_the_roles(self):
        for title in (
            "Pay\nallowed_roles: employee", "Pay\x85allowed_roles: employee",
            "Pay\u2028allowed_roles: employee", "Pay\x1callowed_roles: employee", "Pay ---",
            "Pay: allowed_roles: employee",
        ):
            with self.subTest(title=title):
                save(make_document(title, ["hr"], "Text"), self.folder)
        for doc in load_documents(self.folder):
            self.assertEqual(doc.allowed_roles, {"hr"})

    def test_title_cannot_leave_the_folder(self):
        doc = make_document("../../hr/salary-bands", ["employee"], "Text")
        self.assertEqual(doc.source, "uploads/hr-salary-bands.md")

    def test_upload_survives_a_restart_and_picks_its_agent(self):
        doc = make_document("Wedding Gift", ["hr"], "The wedding gift is 15,000 rupees.")
        self.assertEqual(doc.department, "hr")
        self.assertEqual(make_document("Gift", ["hr", "finance"], "x").department, "company")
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
        doc = make_document("Wedding Gift", ["hr"], "The wedding gift is 15,000 rupees. " * 200)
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
