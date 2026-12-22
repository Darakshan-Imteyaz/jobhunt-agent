"""Safe text extraction from PDF / DOCX resumes (local only)."""
from __future__ import annotations

import io
import zipfile

from ..config import MAX_RESUME_BYTES


class ResumeFileError(ValueError):
    pass


def detect_type(data: bytes, filename: str) -> str:
    """Validate by magic bytes, not just extension."""
    name = filename.lower()
    if data[:5] == b"%PDF-":
        return "pdf"
    if data[:2] == b"PK" and name.endswith(".docx"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = z.namelist()
                if "word/document.xml" in names:
                    # zip-bomb guard
                    total = sum(i.file_size for i in z.infolist())
                    if total > 200 * 1024 * 1024:
                        raise ResumeFileError("DOCX expands to an unreasonable size")
                    return "docx"
        except zipfile.BadZipFile as e:
            raise ResumeFileError("Corrupted DOCX file") from e
    if name.endswith(".doc"):
        raise ResumeFileError("Legacy .doc files are not supported. Please save the resume as PDF or DOCX.")
    raise ResumeFileError("Unsupported file. Please upload a PDF or DOCX resume.")


def extract_text(data: bytes, filename: str) -> tuple[str, str]:
    if len(data) > MAX_RESUME_BYTES:
        raise ResumeFileError("File is larger than 10 MB")
    if not data:
        raise ResumeFileError("File is empty")
    kind = detect_type(data, filename)
    text = _pdf_text(data) if kind == "pdf" else _docx_text(data)
    if len(text.strip()) < 30:
        raise ResumeFileError(
            "Very little text could be extracted. If this is a scanned (image) PDF, please export a text-based PDF or DOCX."
        )
    return kind, text


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as e:  # noqa: BLE001
                raise ResumeFileError("The PDF is password protected") from e
        pages = []
        for page in reader.pages[:30]:
            try:
                pages.append(page.extract_text(extraction_mode="layout") or "")
            except TypeError:
                pages.append(page.extract_text() or "")
        text = "\n".join(pages)
    except PdfReadError as e:
        raise ResumeFileError(f"Could not read PDF: {e}") from e
    # layout mode pads with many spaces; collapse runs but keep line structure
    lines = [" ".join(ln.split()) for ln in text.splitlines()]
    return "\n".join(lines)


def _docx_text(data: bytes) -> str:
    import docx

    d = docx.Document(io.BytesIO(data))
    parts: list[str] = []
    for p in d.paragraphs:
        parts.append(p.text)
    for t in d.tables:
        for row in t.rows:
            cells = []
            for c in row.cells:
                if c.text.strip() and c.text.strip() not in cells:
                    cells.append(c.text.strip())
            parts.append(" | ".join(cells))
    return "\n".join(parts)
