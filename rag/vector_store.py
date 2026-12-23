import uuid
from functools import lru_cache

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchAny,
    PayloadSchemaType,
    PointStruct,
    VectorParams,
)
from sentence_transformers import SentenceTransformer

from backend.config import settings
from backend.database import SessionLocal
from backend.models import Document
from ingestion.parser import DocumentElement
from ingestion.pipeline import ingest_document

COLLECTION_NAME = "maintidoc_text"
EMBEDDING_MODEL_NAME = "intfloat/multilingual-e5-small"
VECTOR_SIZE = 384


@lru_cache(maxsize=1)
def get_embedding_model() -> SentenceTransformer:
    """Charge le modèle une seule fois en mémoire (évite de le recharger à chaque appel)."""
    return SentenceTransformer(EMBEDDING_MODEL_NAME, device="cpu")


def get_qdrant_client() -> QdrantClient:
    return QdrantClient(
        host=settings.qdrant_host,
        port=settings.qdrant_http_port,
        timeout=10,
    )


def ensure_collection() -> None:
    """Crée la collection Qdrant et les index de filtrage sécurité si absents."""
    client = get_qdrant_client()
    existing = {c.name for c in client.get_collections().collections}
    if COLLECTION_NAME not in existing:
        client.create_collection(
            collection_name=COLLECTION_NAME,
            vectors_config=VectorParams(size=VECTOR_SIZE, distance=Distance.COSINE),
        )
        # Index sur allowed_groups et equipment_type pour un filtrage rapide
        client.create_payload_index(
            collection_name=COLLECTION_NAME,
            field_name="allowed_groups",
            field_schema=PayloadSchemaType.KEYWORD,
        )
        client.create_payload_index(
            collection_name=COLLECTION_NAME,
            field_name="equipment_type",
            field_schema=PayloadSchemaType.KEYWORD,
        )


def _point_id(element: DocumentElement) -> str:
    """Génère un UUID stable pour éviter les doublons lors d'une réindexation."""
    key = f"{element.document_id}:{element.version}:{element.element_id}"
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, key))


def index_document(document_id: str, version: str = "v1") -> int:
    """Ingère un PDF depuis RustFS, génère ses embeddings et l'indexe dans Qdrant."""
    ensure_collection()
    elements = ingest_document(document_id=document_id, version=version)
    text_elements = [el for el in elements if el.element_type == "text" and el.content.strip()]

    if not text_elements:
        return 0

    model = get_embedding_model()
    passages = [f"passage: {el.content}" for el in text_elements]
    vectors = model.encode(passages, normalize_embeddings=True).tolist()

    points = [
        PointStruct(
            id=_point_id(el),
            vector=vec,
            payload=el.to_dict(),
        )
        for el, vec in zip(text_elements, vectors)
    ]

    client = get_qdrant_client()
    client.upsert(collection_name=COLLECTION_NAME, points=points)

    # Marquer le document comme "indexed" dans PostgreSQL
    with SessionLocal() as db:
        doc = db.query(Document).filter_by(document_id=document_id, version=version).first()
        if doc:
            doc.status = "indexed"
            db.commit()

    return len(points)


def search_text(
    query: str,
    user_groups: list[str],
    top_k: int = 5,
    equipment_type: str | None = None,
) -> list[dict]:
    """Recherche sémantique filtrée strictement par les groupes d'accès de l'utilisateur."""
    if not user_groups:
        return []

    ensure_collection()
    model = get_embedding_model()
    query_vec = model.encode(f"query: {query}", normalize_embeddings=True).tolist()

    must_conditions = [
        FieldCondition(key="allowed_groups", match=MatchAny(any=user_groups))
    ]
    if equipment_type:
        must_conditions.append(
            FieldCondition(key="equipment_type", match=MatchAny(any=[equipment_type]))
        )

    client = get_qdrant_client()
    results = client.query_points(
        collection_name=COLLECTION_NAME,
        query=query_vec,
        query_filter=Filter(must=must_conditions),
        limit=top_k,
        with_payload=True,
    )

    return [
        {
            "score": round(hit.score, 4),
            "document_id": hit.payload.get("document_id"),
            "version": hit.payload.get("version"),
            "page": hit.payload.get("page"),
            "element_id": hit.payload.get("element_id"),
            "equipment_type": hit.payload.get("equipment_type"),
            "content": hit.payload.get("content"),
        }
        for hit in results.points
    ]
