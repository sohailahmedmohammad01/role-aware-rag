"""Turn an uploaded file into a document, and save it."""
import base64
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from rag import config
from rag.documents import HEADER, ROLES, Document, UploadError, parse_document
from rag.images import PictureReader

MAX_BYTES = 20 * 1024 * 1024
MAX_WORDS = 20_000
MAX_SECONDS = 60


@dataclass(frozen=True)
class Content:
    text: str
    pictures: int = 0
    # Pictures and charts with nothing readable in them. The person uploading is told.
    unread: int = 0


def read_file(data: bytes, reader: PictureReader) -> Content:
    """Get the text out of a file, including the text in its pictures."""
    if len(data) > MAX_BYTES:
        raise UploadError("The file is larger than 20 MB.")

    parts = _take_apart(data)
    texts, pictures, unread = [], 0, parts["unread"]
    for item in parts["items"]:
        if "text" in item:
            texts.append(item["text"])
            continue
        found = reader.read(base64.b64decode(item["picture"])).strip()
        if found:
            pictures += 1
            texts.append(found)
        else:
            unread += 1

    # Drop a header inside the file. The roles chosen on the form are the only ones used.
    text = HEADER.sub("", "\n\n".join(texts)).strip()
    words = len(text.split())
    if not words and unread:
        raise UploadError("No text could be read. Describing a photo without writing needs Gemini.")
    if not words:
        raise UploadError("The file has no text.")
    if words > MAX_WORDS:
        raise UploadError(f"The document has more than {MAX_WORDS:,} words. Split it into parts.")
    return Content(text, pictures, unread)


def _take_apart(data: bytes) -> dict:
    """Open the file in a separate process, with a time limit and without our secrets."""
    damaged = UploadError("This file can't be read. It may be damaged.")
    try:
        done = subprocess.run(
            [sys.executable, "-m", "rag.extract"],
            input=data, capture_output=True, timeout=MAX_SECONDS, cwd=config.ROOT, env={},
        )
        result = json.loads(done.stdout) if done.returncode == 0 else None
    except subprocess.TimeoutExpired:
        raise UploadError("The file took too long to read. Split it into parts.") from None
    except ValueError:
        raise damaged from None
    if result is None:
        raise damaged
    if "error" in result:
        raise UploadError(result["error"])
    return result


def make_document(title: str, roles: list[str], text: str) -> Document:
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
    return Document(f"uploads/{slug}.md", title, frozenset(roles), text.strip())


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
