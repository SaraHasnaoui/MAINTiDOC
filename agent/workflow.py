from typing import TypedDict

from langgraph.graph import END, StateGraph

from agent.schemas import MaintiDocResponse, ProposedTicketAction
from agent.vlm_client import generate_answer
from backend.database import SessionLocal
from backend.models import User
from mcp_server.tools import get_equipment_history, get_open_tickets
from rag.retriever import hybrid_search

MAX_MCP_CALLS = 3


class AgentState(TypedDict, total=False):
    username: str
    user_groups: list[str]
    question: str
    equipment_code: str | None
    request_ticket: bool
    image_bytes: bytes | None
    image_mime: str
    sources: list[dict]
    history: list[dict]
    open_tickets: list[dict]
    mcp_calls: int
    response: MaintiDocResponse
    access_error: str | None


def check_access_node(state: AgentState) -> dict:
    """Etape 1 : verifie l'identite de l'utilisateur et recupere ses groupes."""
    username = state.get("username", "")
    with SessionLocal() as db:
        user = db.query(User).filter_by(username=username).first()
        if not user:
            return {
                "user_groups": [],
                "access_error": f"Utilisateur inconnu : {username}",
                "response": MaintiDocResponse(
                    status="abstained",
                    answer="Acces refuse : utilisateur non reconnu.",
                    uncertainties=["Authentification requise."],
                    model_mode="policy",
                ),
            }
        return {"user_groups": list(user.access_groups or []), "access_error": None, "mcp_calls": 0}


def route_after_access(state: AgentState) -> str:
    return END if state.get("access_error") else "retrieve_sources"


def retrieve_sources_node(state: AgentState) -> dict:
    """Etape 2 : recherche hybride RRF filtree par les droits d'acces."""
    hits = hybrid_search(
        query=state["question"],
        user_groups=state.get("user_groups", []),
        top_k=3,
        use_reranker=False,
    )
    return {"sources": hits}


def consult_mcp_node(state: AgentState) -> dict:
    """Etape 3 : consulte l'historique et les tickets ouverts via MCP (budget limite)."""
    eq_code = state.get("equipment_code")
    mcp_calls = state.get("mcp_calls", 0)
    if not eq_code or mcp_calls >= MAX_MCP_CALLS:
        return {"history": [], "open_tickets": []}

    username = state["username"]
    try:
        history = get_equipment_history(eq_code, username)
        mcp_calls += 1
        open_tickets = get_open_tickets(eq_code, username) if mcp_calls < MAX_MCP_CALLS else []
        if mcp_calls < MAX_MCP_CALLS:
            mcp_calls += 1
        return {"history": history, "open_tickets": open_tickets, "mcp_calls": mcp_calls}
    except (PermissionError, ValueError) as exc:
        return {
            "history": [],
            "open_tickets": [],
            "mcp_calls": mcp_calls + 1,
            "access_error": str(exc),
        }


def synthesize_answer_node(state: AgentState) -> dict:
    """Etape 4 : genere et valide la reponse structuree avec citations."""
    resp = generate_answer(
        question=state["question"],
        sources=state.get("sources", []),
        image_bytes=state.get("image_bytes"),
        image_mime=state.get("image_mime", "image/jpeg"),
    )
    if state.get("access_error"):
        resp.uncertainties.append(f"Consultation MCP refusee : {state['access_error']}")
    return {"response": resp}


def prepare_ticket_draft_node(state: AgentState) -> dict:
    """Etape 5 : prepare un brouillon de ticket sans jamais le creer automatiquement."""
    resp = state["response"]
    eq_code = state.get("equipment_code")
    should_draft = (
        state.get("request_ticket")
        and eq_code
        and not state.get("access_error")
        and resp.status == "answered"
    )
    if not should_draft:
        return {}

    resp.proposed_action = ProposedTicketAction(
        equipment_code=eq_code,
        title=f"Verification suite a question : {state['question'][:60]}",
        description=(
            f"Demande de '{state['username']}'.\n"
            f"Question : {state['question']}\n"
            f"Sources citees : {[c.element_id for c in resp.citations]}"
        ),
        requires_human_approval=True,
    )
    return {"response": resp}


def build_maintidoc_graph():
    graph = StateGraph(AgentState)
    graph.add_node("check_access", check_access_node)
    graph.add_node("retrieve_sources", retrieve_sources_node)
    graph.add_node("consult_mcp", consult_mcp_node)
    graph.add_node("synthesize_answer", synthesize_answer_node)
    graph.add_node("prepare_ticket_draft", prepare_ticket_draft_node)

    graph.set_entry_point("check_access")
    graph.add_conditional_edges("check_access", route_after_access)
    graph.add_edge("retrieve_sources", "consult_mcp")
    graph.add_edge("consult_mcp", "synthesize_answer")
    graph.add_edge("synthesize_answer", "prepare_ticket_draft")
    graph.add_edge("prepare_ticket_draft", END)
    return graph.compile()


maintidoc_agent = build_maintidoc_graph()
