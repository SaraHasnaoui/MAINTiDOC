from backend.database import SessionLocal
from backend.models import Document
from backend.storage import download_bytes
from ingestion.parser import DocumentElement, parse_pdf_bytes


def ingest_document(document_id: str, version: str = "v1") -> list[DocumentElement]:
    """Récupère un PDF depuis RustFS, extrait ses passages et met à jour son statut."""
    with SessionLocal() as db:
        doc = (
            db.query(Document)
            .filter_by(document_id=document_id, version=version)
            .first()
        )
        if not doc:
            raise ValueError(f"Document introuvable en base : {document_id} ({version})")

        pdf_bytes = download_bytes(doc.storage_bucket, doc.storage_key)
        elements = parse_pdf_bytes(
            pdf_bytes=pdf_bytes,
            document_id=doc.document_id,
            version=doc.version,
            equipment_type=doc.equipment_type,
            allowed_groups=doc.allowed_groups,
        )

        doc.status = "parsed"
        db.commit()
        return elements
