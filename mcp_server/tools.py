from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
import secrets

from backend.database import SessionLocal
from backend.models import Equipment, Ticket, User

# Cle de signature chargee depuis l'environnement (jamais en dur dans Git)
_EPHEMERAL_DEV_SECRET = secrets.token_hex(32)


def _get_signing_secret() -> bytes:
    return os.getenv("MCP_APPROVAL_SECRET", _EPHEMERAL_DEV_SECRET).encode("utf-8")


def _canonical_ticket_payload(
    username: str,
    equipment_id: str,
    title: str,
    description: str,
) -> bytes:
    payload = {
        "username": username.strip(),
        "equipment_id": equipment_id.strip(),
        "title": title.strip(),
        "description": description.strip(),
    }
    return json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")


def issue_approval_token(
    username: str,
    equipment_id: str,
    title: str,
    description: str,
) -> str:
    """Genere un jeton d'approbation lie a l'utilisateur et au contenu EXACT du ticket."""
    msg = _canonical_ticket_payload(username, equipment_id, title, description)
    return hmac.new(_get_signing_secret(), msg, hashlib.sha256).hexdigest()


def _verify_approval_token(
    token: str,
    username: str,
    equipment_id: str,
    title: str,
    description: str,
) -> bool:
    if not token:
        return False
    expected = issue_approval_token(username, equipment_id, title, description)
    return hmac.compare_digest(token, expected)


def _authorize_user_and_equipment(db, username: str, equipment_code: str) -> tuple[User, Equipment]:
    """Verifie cote serveur que l'utilisateur existe et a acces a la famille de l'equipement."""
    user = db.query(User).filter_by(username=username).first()
    if not user:
        raise PermissionError(f"Utilisateur inconnu : {username}")

    equipment = db.query(Equipment).filter_by(code=equipment_code).first()
    if not equipment:
        raise ValueError(f"Equipement introuvable : {equipment_code}")

    if equipment.family not in (user.access_groups or []):
        raise PermissionError(
            f"Acces refuse : '{username}' n'a pas acces a la famille '{equipment.family}'."
        )
    return user, equipment


def _ticket_to_dict(t: Ticket, equipment_code: str) -> dict:
    return {
        "id": t.id,
        "equipment_id": equipment_code,
        "title": t.title,
        "description": t.description,
        "status": t.status,
        "created_by": t.created_by,
        "approved_by": t.approved_by,
        "created_at": t.created_at.isoformat() if t.created_at else None,
    }


def get_equipment_history(equipment_id: str, username: str) -> list[dict]:
    """Outil MCP : retourne l'historique complet des interventions autorisees."""
    with SessionLocal() as db:
        _, eq = _authorize_user_and_equipment(db, username, equipment_id)
        tickets = (
            db.query(Ticket)
            .filter_by(equipment_id=eq.id)
            .order_by(Ticket.created_at.desc())
            .all()
        )
        return [_ticket_to_dict(t, eq.code) for t in tickets]


def get_open_tickets(equipment_id: str, username: str) -> list[dict]:
    """Outil MCP : retourne uniquement les tickets ouverts ou en cours."""
    with SessionLocal() as db:
        _, eq = _authorize_user_and_equipment(db, username, equipment_id)
        tickets = (
            db.query(Ticket)
            .filter(
                Ticket.equipment_id == eq.id,
                Ticket.status.in_(["open", "in_progress"]),
            )
            .order_by(Ticket.created_at.desc())
            .all()
        )
        return [_ticket_to_dict(t, eq.code) for t in tickets]


def create_ticket(
    equipment_id: str,
    title: str,
    description: str,
    approval_token: str,
    username: str,
    idempotency_key: str,
) -> dict:
    """Outil MCP : cree un ticket uniquement apres approbation humaine valide."""
    if not _verify_approval_token(approval_token, username, equipment_id, title, description):
        raise PermissionError(
            "Creation refusee : approval_token invalide ou contenu modifie apres approbation."
        )

    if not idempotency_key or not idempotency_key.strip():
        raise ValueError("idempotency_key obligatoire pour eviter les doublons.")

    with SessionLocal() as db:
        user, eq = _authorize_user_and_equipment(db, username, equipment_id)

        existing = db.query(Ticket).filter_by(idempotency_key=idempotency_key).first()
        if existing:
            result = _ticket_to_dict(existing, eq.code)
            result["already_existed"] = True
            return result

        ticket = Ticket(
            equipment_id=eq.id,
            title=title.strip(),
            description=description.strip(),
            status="open",
            created_by=user.username,
            approved_by=user.username,
            approved_at=datetime.now(timezone.utc),
            idempotency_key=idempotency_key.strip(),
        )
        db.add(ticket)
        db.commit()
        db.refresh(ticket)
        result = _ticket_to_dict(ticket, eq.code)
        result["already_existed"] = False
        return result
