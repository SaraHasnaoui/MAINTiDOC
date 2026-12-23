import hashlib
import re

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, UploadFile
from qdrant_client import QdrantClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import engine, get_db
from backend.models import Document, Equipment, User
from backend.schemas import DocumentOut, EquipmentOut
from backend.storage import DEFAULT_BUCKET, delete_object, get_s3_client, upload_bytes

MAX_UPLOAD_SIZE_BYTES = 20 * 1024 * 1024  # 20 Mo
ALLOWED_CONTENT_TYPES = {"application/pdf", "image/png", "image/jpeg"}

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="API documentaire multimodale et agentique pour la maintenance.",
)


def _safe_slug(value: str) -> str:
    """Nettoie un identifiant pour construire une clé S3 sûre."""
    return re.sub(r"[^a-zA-Z0-9._-]+", "_", value.strip())


def check_postgres() -> dict:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ok"}
    except Exception as exc:
        return {"status": "error", "detail": type(exc).__name__}


def check_qdrant() -> dict:
    try:
        client = QdrantClient(
            host=settings.qdrant_host,
            port=settings.qdrant_http_port,
            timeout=3,
        )
        collections = client.get_collections().collections
        return {"status": "ok", "collections_count": len(collections)}
    except Exception as exc:
        return {"status": "error", "detail": type(exc).__name__}


def check_rustfs() -> dict:
    try:
        s3 = get_s3_client()
        buckets = s3.list_buckets().get("Buckets", [])
        return {"status": "ok", "buckets_count": len(buckets)}
    except Exception as exc:
        return {"status": "error", "detail": type(exc).__name__}


@app.get("/")
def root():
    return {"service": settings.app_name, "version": settings.app_version}


@app.get("/health")
def health():
    checks = {
        "postgres": check_postgres(),
        "qdrant": check_qdrant(),
        "rustfs": check_rustfs(),
    }
    all_ok = all(item["status"] == "ok" for item in checks.values())
    return {
        "status": "ok" if all_ok else "degraded",
        "services": checks,
    }


@app.get("/equipments", response_model=list[EquipmentOut])
def list_equipments(db: Session = Depends(get_db)):
    return db.query(Equipment).order_by(Equipment.code).all()


@app.get("/documents", response_model=list[DocumentOut])
def list_documents(
    username: str = Query(..., description="Nom d'utilisateur (auth simulée pour le prototype)"),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter_by(username=username).first()
    if not user:
        raise HTTPException(status_code=404, detail="Utilisateur inconnu.")

    user_groups = set(user.access_groups or [])
    docs = db.query(Document).order_by(Document.created_at.desc()).all()
    # Filtrage strict côté serveur : on ne retourne que les documents autorisés
    return [doc for doc in docs if user_groups.intersection(doc.allowed_groups or [])]


@app.post("/documents/upload", response_model=DocumentOut, status_code=201)
async def upload_document(
    file: UploadFile = File(...),
    document_id: str = Form(...),
    title: str = Form(...),
    version: str = Form("v1"),
    equipment_type: str = Form(...),
    allowed_groups: str = Form(..., description="Groupes séparés par des virgules, ex: pompes,compresseurs"),
    equipment_code: str | None = Form(None),
    db: Session = Depends(get_db),
):
    if file.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(status_code=400, detail=f"Type non autorisé : {file.content_type}")

    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Le fichier est vide.")
    if len(data) > MAX_UPLOAD_SIZE_BYTES:
        raise HTTPException(status_code=413, detail="Fichier trop volumineux (max 20 Mo).")

    groups = [g.strip() for g in allowed_groups.split(",") if g.strip()]
    if not groups:
        raise HTTPException(status_code=400, detail="Au moins un groupe d'accès est requis.")

    equipment_id = None
    if equipment_code:
        eq = db.query(Equipment).filter_by(code=equipment_code).first()
        if not eq:
            raise HTTPException(status_code=404, detail=f"Équipement introuvable : {equipment_code}")
        equipment_id = eq.id

    sha256_hash = hashlib.sha256(data).hexdigest()
    safe_doc = _safe_slug(document_id)
    safe_ver = _safe_slug(version)
    safe_name = _safe_slug(file.filename or "document.pdf")
    object_key = f"{safe_doc}/{safe_ver}/{safe_name}"

    # 1. Stockage dans RustFS
    upload_bytes(DEFAULT_BUCKET, object_key, data, file.content_type)

    # 2. Enregistrement des métadonnées dans PostgreSQL
    doc = Document(
        document_id=document_id.strip(),
        title=title.strip(),
        version=version.strip(),
        equipment_type=equipment_type.strip(),
        equipment_id=equipment_id,
        allowed_groups=groups,
        storage_bucket=DEFAULT_BUCKET,
        storage_key=object_key,
        content_type=file.content_type,
        file_size_bytes=len(data),
        sha256_hash=sha256_hash,
        status="uploaded",
    )
    db.add(doc)
    try:
        db.commit()
        db.refresh(doc)
    except IntegrityError:
        db.rollback()
        # Rollback RustFS pour ne laisser aucun fichier orphelin
        delete_object(DEFAULT_BUCKET, object_key)
        raise HTTPException(
            status_code=409,
            detail=f"Le document '{document_id}' en version '{version}' existe déjà.",
        )

    return doc
