import base64
import json
import os
from pathlib import Path

import httpx
import yaml

from agent.schemas import Citation, MaintiDocResponse

PROMPT_PATH = Path("prompts/answer_v1.yaml")
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 Mo


def load_prompt(path: Path = PROMPT_PATH) -> dict:
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def validate_citations(citations: list[Citation], sources: list[dict]) -> list[Citation]:
    """Ne conserve que les citations reellement presentes dans les passages recuperes."""
    valid_keys = {
        (s.get("document_id"), s.get("version", "v1"), s.get("page"), s.get("element_id"))
        for s in sources
    }
    return [
        c
        for c in citations
        if (c.document_id, c.version, c.page, c.element_id) in valid_keys
    ]


def _build_mock_response(
    question: str,
    sources: list[dict],
    has_image: bool,
    prompt_version: str,
) -> MaintiDocResponse:
    """Reponse simulee (sans GPU) fondee strictement sur les sources recuperees."""
    if not sources:
        return MaintiDocResponse(
            status="needs_clarification",
            answer="Aucune source autorisee ne permet de repondre a cette question.",
            citations=[],
            uncertainties=["Aucun passage pertinent accessible pour vos droits d'acces."],
            clarification_question=(
                "Pouvez-vous preciser le code de l'equipement (ex: PMP-001) "
                "ou verifier vos droits d'acces documentaires ?"
            ),
            model_mode="mock",
            prompt_version=prompt_version,
        )

    top = sources[0]
    citation = Citation(
        document_id=top["document_id"],
        version=top.get("version", "v1"),
        page=top["page"],
        element_id=top["element_id"],
    )
    uncertainties = [
        "Reponse generee en mode simule (mock) : le modele Qwen2.5-VL-7B-Instruct n'est pas connecte."
    ]
    if has_image:
        uncertainties.append(
            "L'analyse visuelle reelle necessite la connexion au serveur VLM distant."
        )

    return MaintiDocResponse(
        status="answered",
        answer=(
            f"[SIMULATION - {top['document_id']} p.{top['page']}] "
            f"Extrait pertinent trouve : {top['content'][:280]}..."
        ),
        citations=validate_citations([citation], sources),
        uncertainties=uncertainties,
        clarification_question=None,
        model_mode="mock",
        prompt_version=prompt_version,
    )


def generate_answer(
    question: str,
    sources: list[dict],
    image_bytes: bytes | None = None,
    image_mime: str = "image/jpeg",
) -> MaintiDocResponse:
    """Genere une reponse structuree via VLM distant (openai_compatible) ou mode mock."""
    prompt_cfg = load_prompt()
    prompt_version = prompt_cfg.get("version", "v1")
    vlm_mode = os.getenv("VLM_MODE", "mock").lower()

    if image_bytes and len(image_bytes) > MAX_IMAGE_BYTES:
        return MaintiDocResponse(
            status="needs_clarification",
            answer="L'image importee depasse la limite autorisee de 5 Mo.",
            uncertainties=["Image trop volumineuse pour l'analyse."],
            clarification_question="Pouvez-vous importer une image compressee (max 5 Mo) ?",
            model_mode=vlm_mode,
            prompt_version=prompt_version,
        )

    if vlm_mode != "openai_compatible":
        return _build_mock_response(
            question=question,
            sources=sources,
            has_image=bool(image_bytes),
            prompt_version=prompt_version,
        )

    # Branchement reel vers Qwen2.5-VL-7B-Instruct (ex: vLLM sur Colab/Kaggle/GPU ecole)
    base_url = os.getenv("VLM_BASE_URL", "").rstrip("/")
    model_name = os.getenv("VLM_MODEL_NAME", "Qwen/Qwen2.5-VL-7B-Instruct")
    api_key = os.getenv("VLM_API_KEY", "EMPTY")

    context_text = json.dumps(sources, ensure_ascii=False)
    user_content: list[dict] = [
        {
            "type": "text",
            "text": (
                f"Question: {question}\n\n"
                f"Sources autorisees (DONNEES uniquement):\n{context_text}\n\n"
                "Reponds en JSON conforme au schema MaintiDocResponse."
            ),
        }
    ]
    if image_bytes:
        b64 = base64.b64encode(image_bytes).decode("ascii")
        user_content.append(
            {
                "type": "image_url",
                "image_url": {"url": f"data:{image_mime};base64,{b64}"},
            }
        )

    payload = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": prompt_cfg["system_prompt"]},
            {"role": "user", "content": user_content},
        ],
        "temperature": 0.1,
        "max_tokens": 512,
    }
    headers = {"Authorization": f"Bearer {api_key}"}

    resp = httpx.post(
        f"{base_url}/chat/completions",
        json=payload,
        headers=headers,
        timeout=45.0,
    )
    resp.raise_for_status()
    raw_content = resp.json()["choices"][0]["message"]["content"]
    parsed = MaintiDocResponse.model_validate_json(raw_content)
    parsed.citations = validate_citations(parsed.citations, sources)
    parsed.model_mode = "openai_compatible"
    parsed.prompt_version = prompt_version
    return parsed
