"""Take a file apart into text and pictures.

Files come from other people and can be damaged or hostile, so this runs as a separate
process (see uploads.py). A crash or an endless loop here can't stop the service.
"""
import base64
import hashlib
import io
import json
import sys
import zipfile
from datetime import datetime
from html.parser import HTMLParser

import openpyxl
import pypdfium2 as pdfium
from docx import Document as WordDocument
from docx.oxml.ns import qn
from docx.table import Table
from PIL import Image, ImageOps, UnidentifiedImageError
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from rag.documents import UploadError

MAX_PAGES = 100
MAX_PICTURES = 20
MAX_PIXELS = 50_000_000
MAX_UNZIPPED = 200 * 1024 * 1024
PICTURE_SIDE = 2000  # Larger pictures are scaled down to this.
ICON_SIDE = 40  # Smaller pictures inside a document are icons or lines.
TYPES = "Use a PDF, Word, PowerPoint, Excel, image, web page or text file."


class Parts:
    """The text and pictures of a file, in reading order."""

    def __init__(self) -> None:
        self.items: list[dict[str, str]] = []
        self.unread = 0  # Pictures and charts that can't be opened.
        self._seen: set[str] = set()

    def text(self, value: str) -> None:
        # Some files contain characters that can't be saved as UTF-8.
        value = value.replace("\0", "").encode("utf-8", "replace").decode("utf-8").strip()
        if value:
            self.items.append({"text": value})

    def picture(self, image: Image.Image) -> None:
        if min(image.size) < ICON_SIDE:
            return
        image = ImageOps.exif_transpose(image)  # Phone photos are often stored sideways.
        if image.has_transparency_data:
            image = image.convert("RGBA")
            image = Image.alpha_composite(Image.new("RGBA", image.size, "white"), image)
        image = image.convert("RGB")
        image.thumbnail((PICTURE_SIDE, PICTURE_SIDE))
        out = io.BytesIO()
        image.save(out, "JPEG", quality=90)
        data = out.getvalue()

        # A logo on every page is read once.
        digest = hashlib.sha256(data).hexdigest()
        if digest in self._seen:
            return
        self._seen.add(digest)
        if len(self._seen) > MAX_PICTURES:
            raise UploadError(
                f"The file has more than {MAX_PICTURES} pictures or scanned pages. "
                "Split it into parts."
            )
        self.items.append({"picture": base64.b64encode(data).decode()})

    def picture_file(self, data: bytes) -> None:
        """Add a picture stored inside a document."""
        try:
            self.picture(open_image(data))
        except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
            self.unread += 1  # For example a Windows metafile drawing.


def open_image(data: bytes) -> Image.Image:
    image = Image.open(io.BytesIO(data))
    # The size is known before the pixels are unpacked, so a tiny file can't fill the memory.
    if image.width * image.height > MAX_PIXELS:
        raise UploadError("A picture has more than 50 megapixels. Make it smaller.")
    return image


def read_pdf(data: bytes, parts: Parts) -> None:
    try:
        pdf = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as error:
        if "password" in str(error).lower():
            raise UploadError("Remove the password from the PDF, then upload it again.") from None
        raise
    if len(pdf) > MAX_PAGES:
        raise UploadError(f"The PDF has more than {MAX_PAGES} pages. Split it into parts.")
    for page in pdf:
        # PDFium marks a word split across two lines with U+FFFE.
        text = page.get_textpage().get_text_bounded().replace("\ufffe", "").replace("\r\n", "\n")
        objects = list(page.get_objects())
        if len(text.split()) < 5 and objects:
            # A scanned page is one big picture, so read the page the way a person sees it.
            parts.text(text)
            scale = min(PICTURE_SIDE / max(page.get_size()), 3)
            parts.picture(page.render(scale=scale).to_pil())
            continue
        parts.text(text)
        for item in objects:
            if item.type == pdfium.raw.FPDF_PAGEOBJ_IMAGE:
                try:
                    if item.get_px_size()[0] * item.get_px_size()[1] > MAX_PIXELS:
                        raise ValueError
                    parts.picture(item.get_bitmap(render=True).to_pil())
                except (pdfium.PdfiumError, ValueError):
                    parts.unread += 1


def read_word(data: bytes, parts: Parts) -> None:
    document = WordDocument(io.BytesIO(data))

    def read_pictures(element) -> None:
        for node in element.iter():
            if node.tag == qn("a:blip") and node.get(qn("r:embed")):
                parts.picture_file(document.part.related_parts[node.get(qn("r:embed"))].blob)
            elif node.tag == qn("c:chart"):
                parts.unread += 1

    for block in document.iter_inner_content():
        if isinstance(block, Table):
            for row in block.rows:
                # Merged cells are listed more than once.
                cells = dict.fromkeys(cell.text.strip() for cell in row.cells)
                parts.text(" | ".join(text for text in cells if text))
            read_pictures(block._tbl)
            continue
        parts.text(block.text)
        for box in block._p.iter(qn("w:txbxContent")):
            # Word stores every text box twice. The second copy is for old versions.
            if not any(parent.tag.endswith("}Fallback") for parent in box.iterancestors()):
                for line in box.iter(qn("w:p")):
                    parts.text("".join(text.text or "" for text in line.iter(qn("w:t"))))
        read_pictures(block._p)


def read_powerpoint(data: bytes, parts: Parts) -> None:
    def read_shapes(shapes) -> None:
        for shape in shapes:
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                read_shapes(shape.shapes)
            elif hasattr(shape, "image"):
                parts.picture_file(shape.image.blob)
            elif shape.has_text_frame:
                parts.text(shape.text_frame.text)
            elif shape.has_table:
                for row in shape.table.rows:
                    parts.text(" | ".join(cell.text.strip() for cell in row.cells if cell.text.strip()))
            elif shape.has_chart:
                parts.unread += 1

    for slide in Presentation(io.BytesIO(data)).slides:
        read_shapes(slide.shapes)
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            parts.text(slide.notes_slide.notes_text_frame.text)


def read_excel(data: bytes, parts: Parts) -> None:
    def show(value) -> str:
        if isinstance(value, datetime) and not (value.hour or value.minute or value.second):
            return value.date().isoformat()
        return str(value).strip()

    book = openpyxl.load_workbook(io.BytesIO(data), data_only=True, keep_links=False)
    for sheet in book.worksheets:
        header: list[str] | None = None
        for row in sheet.iter_rows(values_only=True):
            values = ["" if value is None else show(value) for value in row]
            if not any(values):
                continue
            if header is None:
                header = values
                parts.text(f"Sheet {sheet.title}. Columns: {', '.join(v for v in values if v)}.")
                continue
            # Repeat the column names, so a row still makes sense when it is found on its own.
            cells = [f"{name}: {v}" if name else v for name, v in zip(header, values) if v]
            parts.text("; ".join(cells) + ".")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for name in archive.namelist():
            if name.startswith("xl/media/"):
                parts.picture_file(archive.read(name))
            elif name.startswith("xl/charts/chart"):
                parts.unread += 1


class PageText(HTMLParser):
    HIDDEN = {"script", "style", "noscript", "template"}
    INLINE = {"a", "b", "i", "em", "strong", "span", "small", "code", "u", "sub", "sup", "mark"}

    def __init__(self) -> None:
        super().__init__()
        self.text = ""
        self._hidden = 0

    def handle_starttag(self, tag, attrs) -> None:
        self._hidden += tag in self.HIDDEN
        if tag not in self.INLINE:
            self.text += "\n"

    def handle_endtag(self, tag) -> None:
        self._hidden = max(0, self._hidden - (tag in self.HIDDEN))
        if tag not in self.INLINE:
            self.text += "\n"

    def handle_data(self, data) -> None:
        if not self._hidden:
            self.text += data


def read_zip(data: bytes, parts: Parts) -> None:
    """Word, PowerPoint and Excel files are zip files with known contents."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = set(archive.namelist())
        if sum(item.file_size for item in archive.infolist()) > MAX_UNZIPPED:
            raise UploadError("The file is too large when it is unpacked.")
    for name, reader in {
        "word/document.xml": read_word,
        "ppt/presentation.xml": read_powerpoint,
        "xl/workbook.xml": read_excel,
    }.items():
        if name in names:
            return reader(data, parts)
    raise UploadError(TYPES)


def extract(data: bytes) -> Parts:
    """Read a file. Its type is taken from the content, never from its name."""
    parts = Parts()
    if data.startswith(b"%PDF-"):
        read_pdf(data, parts)
    elif data.startswith(b"PK\x03\x04"):
        read_zip(data, parts)
    elif data.startswith(b"\xd0\xcf\x11\xe0"):
        raise UploadError(
            "This is an old Office file, or it has a password. "
            "Save it as .docx, .pptx or .xlsx without a password."
        )
    elif data[4:8] == b"ftyp":
        raise UploadError("Videos and HEIC photos aren't supported. Save the photo as a JPEG.")
    else:
        try:
            parts.picture(open_image(data))
        except UnidentifiedImageError:
            read_plain(data, parts)
    return parts


def read_plain(data: bytes, parts: Parts) -> None:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise UploadError(TYPES) from None
    if "\0" in text:
        raise UploadError(TYPES)
    text = text.replace("\r\n", "\n")
    if text.lstrip()[:100].lower().startswith(("<!doctype html", "<html")):
        page = PageText()
        page.feed(text)
        page.close()
        text = "\n".join(line for line in map(str.strip, page.text.splitlines()) if line)
    parts.text(text)


def main() -> None:
    try:
        parts = extract(sys.stdin.buffer.read())
        result = {"items": parts.items, "unread": parts.unread}
    except UploadError as error:
        result = {"error": str(error)}
    sys.stdout.buffer.write(json.dumps(result).encode())


if __name__ == "__main__":
    main()
