from collections.abc import Generator
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.config import settings

# Moteur SQLAlchemy partagé par toute l'application
engine = create_engine(settings.database_url, pool_pre_ping=True)

# Fabrique de sessions (1 session par requête HTTP)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    """Classe de base de tous les modèles SQLAlchemy."""
    pass


def get_db() -> Generator[Session, None, None]:
    """Dépendance FastAPI : ouvre une session DB et la ferme proprement."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
