# MaintiDoc

Assistant documentaire multimodal et agentique pour la maintenance industrielle (aide documentaire uniquement : ne pilote aucune machine et ne remplace pas un technicien habilité).

## Architecture

- Infrastructure Docker : PostgreSQL (métadonnées), Qdrant (vecteurs), RustFS (stockage objet S3).
- Backend : FastAPI, SQLAlchemy 2.0, Pydantic Settings, boto3.
- Ingestion : PyMuPDF, découpage avec recouvrement, métadonnées par page et détection `needs_ocr`.
- RAG hybride : `intfloat/multilingual-e5-small` (CPU Apple Silicon) + recherche lexicale + fusion RRF + filtrage strict `allowed_groups`.
- Agentique & MCP : LangGraph (budget MCP max 3 appels), outils `get_equipment_history`, `get_open_tickets`, `create_ticket` avec approbation humaine HMAC-SHA256 et `idempotency_key`.
- VLM : interface découplée `mock` (local sans GPU) ou `openai_compatible` (`Qwen2.5-VL-7B-Instruct` sur GPU distant).
- Interface : Streamlit.

## Lancement rapide (macOS / Apple Silicon)

1. Configurer `.env` à partir de `.env.example` (ne jamais commiter `.env`).
2. Démarrer l'infrastructure : `docker compose up -d`
3. Activer l'environnement Python : `python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`
4. Initialiser PostgreSQL et les données de démo : `python -m backend.seed`
5. Lancer l'API : `uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000`
6. Lancer l'interface : `PYTHONPATH=. streamlit run frontend/app.py`

## Tests et évaluation

- Évaluation RAG : `python -m evaluation.evaluate_rag`
- Tests de sécurité : `python -m unittest tests/test_security.py -v`

## Connexion à Qwen2.5-VL-7B-Instruct distant

Définir dans `.env` : `VLM_MODE=openai_compatible`, `VLM_BASE_URL=<url_vllm>/v1`, `VLM_MODEL_NAME=Qwen/Qwen2.5-VL-7B-Instruct` et `VLM_API_KEY=<cle>`.
