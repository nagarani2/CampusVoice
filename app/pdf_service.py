"""Checks an uploaded PDF and reads its text with PyMuPDF."""

import threading
from dataclasses import dataclass

import pymupdf

MAX_PDF_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_PAGES = 20
MAX_TEXT_CHARS = 60_000
MIN_TEXT_CHARS = 30

# PyMuPDF is not thread-safe and Streamlit uses threads, so read one at a time.
_pdf_lock = threading.Lock()


class InvalidUploadError(ValueError):
    """The file is not acceptable at all."""


class PdfExtractionError(ValueError):
    """The file is a PDF, but its text cannot be used."""


@dataclass(frozen=True)
class PdfText:
    text: str
    empty_pages: list[int]  # Page numbers without any readable text.
    pages: list[str] | None = None


def check_upload(filename: str, data: bytes) -> None:
    """Raise InvalidUploadError unless this looks like a PDF of a sensible size."""
    if not filename.lower().endswith(".pdf"):
        raise InvalidUploadError("Only PDF files are allowed.")
    if not data:
        raise InvalidUploadError("The file is empty.")
    if len(data) > MAX_PDF_BYTES:
        raise InvalidUploadError("The PDF is larger than 10 MB.")
    # A real PDF has this marker near the start, whatever its name says.
    if b"%PDF-" not in data[:1024]:
        raise InvalidUploadError("This file is not a real PDF.")


def extract_pdf_text(data: bytes) -> PdfText:
    """Return the text of a PDF, or raise PdfExtractionError."""
    with _pdf_lock:
        try:
            with pymupdf.open(stream=data, filetype="pdf") as document:
                if document.needs_pass:
                    raise PdfExtractionError("The PDF is password protected.")
                if document.page_count == 0:
                    raise PdfExtractionError("The PDF is damaged or has no pages.")
                if document.page_count > MAX_PAGES:
                    raise PdfExtractionError(
                        f"The PDF has more than {MAX_PAGES} pages."
                    )
                pages = [page.get_text(sort=True).strip() for page in document]
        except PdfExtractionError:
            raise
        except Exception as error:  # PyMuPDF raises several error types.
            raise PdfExtractionError(
                "The PDF is damaged or cannot be read."
            ) from error

    text = "\n\n".join(page for page in pages if page)
    if len("".join(text.split())) < MIN_TEXT_CHARS:
        raise PdfExtractionError(
            "No readable text was found. The PDF may be a scanned image."
        )
    if len(text) > MAX_TEXT_CHARS:
        raise PdfExtractionError("The PDF has too much text to process.")
    empty_pages = [number for number, page in enumerate(pages, start=1) if not page]
    return PdfText(text=text, empty_pages=empty_pages, pages=pages)
