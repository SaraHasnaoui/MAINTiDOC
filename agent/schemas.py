from typing import Literal
from pydantic import BaseModel, Field


class Citation(BaseModel):
    document_id: str
    version: str = "v1"
    page: int
    element_id: str


class ProposedTicketAction(BaseModel):
    equipment_code: str
    title: str
    description: str
    requires_human_approval: bool = True


class MaintiDocResponse(BaseModel):
    """Contrat de sortie strictement aligne sur le cahier des charges MaintiDoc."""

    status: Literal["answered", "needs_clarification", "abstained"]
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)
    clarification_question: str | None = None
    proposed_action: ProposedTicketAction | None = None
    model_mode: str = "mock"
    prompt_version: str = "v1"
