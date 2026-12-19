"""Turn an uploaded PDF, Markdown or text file into a document, and save it."""
import io
import os
import re
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from rag.documents import HEADER, ROLES, Document, parse_document

MAX_BYTES = 5 * 1024 * 1024
MAX_PAGES = 100
MAX_WORDS = 20_000


class UploadError(ValueError):
    """A problem the person uploading can fix. The message is shown to them."""


def read_text(data: bytes) -> str:
    """Get the text out of a file. The type is read from the content, not from its name."""
    if len(data) > MAX_BYTES:
        raise UploadError("The file is larger than 5 MB.")

    if data.startswith(b"%PDF-"):
        text = _read_pdf(data)
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise UploadError("Use a PDF, Markdown or plain text file.") from None
        if "\0" in text:
            raise UploadError("Use a PDF, Markdown or plain text file.")
        text = text.replace("\r\n", "\n")
        # Drop a header inside the file. The roles chosen on the form are the only ones used.
        text = HEADER.sub("", text)

    words = len(text.split())
    if not words:
        raise UploadError("No text found. A scanned PDF needs text recognition (OCR) first.")
    if words > MAX_WORDS:
        raise UploadError(f"The document has more than {MAX_WORDS:,} words. Split it into parts.")
    return text.strip()


def _read_pdf(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise UploadError("Remove the password from the PDF, then upload it again.")
        if len(reader.pages) > MAX_PAGES:
            raise UploadError(f"The PDF has more than {MAX_PAGES} pages. Split it into parts.")
        text = "\n\n".join(page.extract_text() for page in reader.pages)
    except UploadError:
        raise
    # A damaged PDF can fail in many ways inside the parser. All of them mean the same here.
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError):
        raise UploadError("This PDF can't be read. It may be damaged.") from None
    # Some PDFs contain characters that can't be saved as UTF-8.
    return text.replace("\0", "").encode("utf-8", "replace").decode("utf-8")


def make_document(title: str, roles: list[str], data: bytes) -> Document:
    # Joining the words removes line breaks, so a title can't add its own allowed_roles line.
    title = " ".join(title.split())
    if not 3 <= len(title) <= 100:
        raise UploadError("The title must have 3 to 100 characters.")
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    if not slug:
        raise UploadError("The title needs at least one letter from a to z, or a number.")
    if not roles:
        raise UploadError("Choose at least one role that can read the document.")
    if not set(roles) <= set(ROLES):
        raise UploadError("One of the roles doesn't exist.")
    return Document(f"uploads/{slug}.md", title, frozenset(roles), read_text(data))


def save(document: Document, folder: Path) -> bool:
    """Write the document so that it survives a restart. Returns True if it replaced one."""
    roles = ", ".join(sorted(document.allowed_roles))
    raw = f"---\ntitle: {document.title}\nallowed_roles: {roles}\n---\n{document.text}\n"
    if parse_document(raw, document.source) != document:
        raise UploadError("This document can't be saved. Try a simpler title.")

    folder.mkdir(parents=True, exist_ok=True)
    path = folder / Path(document.source).name
    replaced = path.exists()
    # Write to a second file and swap, so a crash never leaves half a document.
    temporary = path.with_suffix(".tmp")
    temporary.write_text(raw, encoding="utf-8")
    os.replace(temporary, path)
    return replaced
