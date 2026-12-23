"""Shared PDF text extraction with pure-Python pypdf fallback."""

from pathlib import Path
from typing import Any


def _load_pymupdf() -> Any:
    """Lazily import PyMuPDF, returning None if blocked or unavailable."""
    try:
        import pymupdf as fitz  # type: ignore

        return fitz
    except (ImportError, OSError):
        return None


def extract_pdf_text(file_path: Path) -> str:
    """Extract plain text from a PDF using PyMuPDF or pure-Python pypdf fallback.

    Returns an empty string for 0-byte or 0-page PDFs. Raises an exception if
    both backends are unavailable or the PDF cannot be parsed.
    """
    if file_path.exists() and file_path.stat().st_size == 0:
        return ""

    fitz = _load_pymupdf()
    if fitz is not None:
        doc = fitz.open(file_path)
        try:
            if len(doc) == 0:
                return ""
            return "".join(page.get_text() for page in doc)
        finally:
            doc.close()

    import pypdf

    reader = pypdf.PdfReader(str(file_path))
    if len(reader.pages) == 0:
        return ""
    return "\n".join((page.extract_text() or "") for page in reader.pages)
