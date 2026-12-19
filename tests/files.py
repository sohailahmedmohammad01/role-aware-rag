"""Make small real files for the upload tests."""
import io
import zipfile

import openpyxl
from docx import Document as WordDocument
from docx.shared import Inches
from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.util import Inches as SlideInches

TEXT = "The gym benefit is 2,500 rupees a month."
IN_PICTURE = "Parking permit costs 1,200 rupees"


def picture(text: str = IN_PICTURE, size=(1000, 200), kind="PNG") -> bytes:
    image = Image.new("RGB", size, "white")
    if text:
        ImageDraw.Draw(image).text((40, 70), text, font=ImageFont.load_default(44), fill="black")
    out = io.BytesIO()
    image.save(out, kind)
    return out.getvalue()


def photo() -> bytes:
    """A picture with no writing in it."""
    out = io.BytesIO()
    Image.linear_gradient("L").resize((600, 400)).save(out, "JPEG")
    return out.getvalue()


def word(*pictures: bytes) -> bytes:
    document = WordDocument()
    document.add_paragraph(TEXT)
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text, table.rows[0].cells[1].text = "Pool", "Free on Fridays"
    for data in pictures:
        document.add_picture(io.BytesIO(data), width=Inches(5))
    document.add_paragraph("The last paragraph.")
    return _bytes(document.save)


def powerpoint(*pictures: bytes) -> bytes:
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[5])
    slide.shapes.title.text = TEXT
    for data in pictures:
        slide.shapes.add_picture(io.BytesIO(data), SlideInches(1), SlideInches(2))
    slide.notes_slide.notes_text_frame.text = "A speaker note."
    return _bytes(deck.save)


def excel() -> bytes:
    book = openpyxl.Workbook()
    book.active.title = "Benefits"
    for row in (["Benefit", "Amount"], ["Gym", 2500], [None, None], ["Phone", 800]):
        book.active.append(row)
    return _bytes(book.save)


def scanned_pdf() -> bytes:
    return _as_pdf(Image.open(io.BytesIO(picture(size=(1000, 1400)))))


def zip_bomb() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b"0" * (201 * 1024 * 1024))
    return out.getvalue()


def _as_pdf(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, "PDF")
    return out.getvalue()


def _bytes(save) -> bytes:
    out = io.BytesIO()
    save(out)
    return out.getvalue()
