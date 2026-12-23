from datetime import datetime, timezone

from backend.database import Base, SessionLocal, engine
from backend.models import Equipment, Ticket, User


def init_and_seed() -> None:
    """Crée les tables si absentes et insère des données fictives de façon idempotente."""
    Base.metadata.create_all(bind=engine)

    with SessionLocal() as db:
        # 1. Utilisateurs fictifs (2 rôles / périmètres d'accès distincts)
        users_data = [
            {
                "username": "tech_pompes",
                "full_name": "Technicien Pompes (démo)",
                "role": "technician",
                "access_groups": ["pompes"],
            },
            {
                "username": "resp_maintenance",
                "full_name": "Responsable Maintenance (démo)",
                "role": "manager",
                "access_groups": ["pompes", "compresseurs"],
            },
        ]
        for data in users_data:
            exists = db.query(User).filter_by(username=data["username"]).first()
            if not exists:
                db.add(User(**data))

        # 2. Deux familles d'équipements (conforme au cahier des charges)
        equipments_data = [
            {
                "code": "PMP-001",
                "name": "Pompe centrifuge Série A",
                "family": "pompes",
                "location": "Atelier Hydraulique - Zone 1",
                "description": "Pompe principale de refroidissement.",
            },
            {
                "code": "CMP-001",
                "name": "Compresseur à vis Série B",
                "family": "compresseurs",
                "location": "Local Pneumatique - Zone 2",
                "description": "Compresseur d'air comprimé principal.",
            },
        ]
        for data in equipments_data:
            exists = db.query(Equipment).filter_by(code=data["code"]).first()
            if not exists:
                db.add(Equipment(**data))

        db.flush()

        # 3. Historique fictif d'interventions (pour tester MCP plus tard)
        pompe = db.query(Equipment).filter_by(code="PMP-001").first()
        compresseur = db.query(Equipment).filter_by(code="CMP-001").first()
        now = datetime.now(timezone.utc)

        tickets_data = [
            {
                "equipment_id": pompe.id,
                "title": "Voyant orange - surchauffe légère",
                "description": "Nettoyage du filtre d'aspiration et contrôle du débit.",
                "status": "closed",
                "created_by": "tech_pompes",
                "approved_by": "resp_maintenance",
                "approved_at": now,
                "idempotency_key": "seed-pmp-001-t1",
            },
            {
                "equipment_id": compresseur.id,
                "title": "Contrôle soupape de décharge",
                "description": "Inspection préventive programmée suite à bruit anormal.",
                "status": "open",
                "created_by": "resp_maintenance",
                "approved_by": "resp_maintenance",
                "approved_at": now,
                "idempotency_key": "seed-cmp-001-t1",
            },
        ]
        for data in tickets_data:
            exists = db.query(Ticket).filter_by(idempotency_key=data["idempotency_key"]).first()
            if not exists:
                db.add(Ticket(**data))

        db.commit()
        print("Initialisation et seed PostgreSQL terminés.")


if __name__ == "__main__":
    init_and_seed()
