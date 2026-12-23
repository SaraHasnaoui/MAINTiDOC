from datetime import datetime
from pydantic import BaseModel, ConfigDict


class EquipmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    family: str
    location: str
    description: str | None = None


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: str
    title: str
    version: str
    equipment_type: str
    equipment_id: int | None = None
    allowed_groups: list[str]
    storage_bucket: str
    storage_key: str
    content_type: str
    file_size_bytes: int
    sha256_hash: str
    status: str
    created_at: datetime
