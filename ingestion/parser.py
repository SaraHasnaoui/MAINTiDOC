from dataclasses import asdict, dataclass
import re

import fitz  # PyMuPDF


@dataclass
class DocumentElement:
    """Unité extraite d'un PDF, prête pour l'indexation Qdrant et les citations."""

    document_id: str
    version: str
    page: int
    element_id: str
    element_type: str  # "text" | "scanned_page_pending_ocr" | "image"
    equipment_type: str
    allowed_groups: list[str]
    content: str
    needs_ocr: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


def _normalize_whitespace(text: str) -> str:
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_into_chunks(text: str, chunk_size: int = 800, overlap: int = 120) -> list[str]:
    """Découpe un texte en passages qui se chevauchent légèrement."""
    cleaned = _normalize_whitespace(text)
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(start + chunk_size, len(cleaned))
        # Essaie de couper proprement sur un espace ou un saut de ligne
        if end < len(cleaned):
            boundary = max(cleaned.rfind("\n", start, end), cleaned.rfind(" ", start, end))
            if boundary > start + chunk_size // 2:
                end = boundary
        chunk = cleaned[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(cleaned):
            break
        start = max(end - overlap, start + 1)
    return chunks


def parse_pdf_bytes(
    pdf_bytes: bytes,
    document_id: str,
    version: str,
    equipment_type: str,
    allowed_groups: list[str],
    chunk_size: int = 800,
    overlap: int = 120,
    min_text_chars_for_ocr_check: int = 30,
) -> list[DocumentElement]:
    """Extrait texte, signalement des scans et métadonnées d'images depuis un PDF."""
    elements: list[DocumentElement] = []

    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        for page_index in range(len(doc)):
            page = doc[page_index]
            page_num = page_index + 1

            raw_text = page.get_text("text") or ""
            cleaned_text = _normalize_whitespace(raw_text)
            images = page.get_images(full=True)

            if len(cleaned_text) >= min_text_chars_for_ocr_check:
                chunks = split_into_chunks(cleaned_text, chunk_size=chunk_size, overlap=overlap)
                for idx, chunk in enumerate(chunks):
                    elements.append(
                        DocumentElement(
                            document_id=document_id,
                            version=version,
                            page=page_num,
                            element_id=f"p{page_num}_txt_{idx}",
                            element_type="text",
                            equipment_type=equipment_type,
                            allowed_groups=list(allowed_groups),
                            content=chunk,
                            needs_ocr=False,
                        )
                    )
            elif images:
                # Page probablement scannée : sera traitée par OCR à l'étape 3.2
                elements.append(
                    DocumentElement(
                        document_id=document_id,
                        version=version,
                        page=page_num,
                        element_id=f"p{page_num}_ocr_pending",
                        element_type="scanned_page_pending_ocr",
                        equipment_type=equipment_type,
                        allowed_groups=list(allowed_groups),
                        content="",
                        needs_ocr=True,
                    )
                )

            # Référence légère des images/schémas présents sur la page
            for img_idx, _ in enumerate(images):
                elements.append(
                    DocumentElement(
                        document_id=document_id,
                        version=version,
                        page=page_num,
                        element_id=f"p{page_num}_img_{img_idx}",
                        element_type="image",
                        equipment_type=equipment_type,
                        allowed_groups=list(allowed_groups),
                        content=f"Image/schéma détecté page {page_num} ({document_id})",
                        needs_ocr=False,
                    )
                )

    return elements
