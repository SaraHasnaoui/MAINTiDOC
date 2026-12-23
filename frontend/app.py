import uuid
import streamlit as st

from agent.workflow import maintidoc_agent
from mcp_server.tools import create_ticket, issue_approval_token

st.set_page_config(page_title="MaintiDoc", page_icon="🛠️", layout="wide")
st.title("MaintiDoc — Assistant documentaire de maintenance")
st.caption(
    "Aide documentaire uniquement : ne pilote aucune machine et ne remplace pas "
    "les procédures de sécurité ni un technicien habilité."
)

# Barre laterale : contexte utilisateur (auth simulee de demonstration)
with st.sidebar:
    st.header("Session (démo)")
    username = st.selectbox("Utilisateur", ["tech_pompes", "resp_maintenance"])
    equipment_choice = st.selectbox("Équipement ciblé", ["PMP-001", "CMP-001", "Aucun"])
    equipment_code = None if equipment_choice == "Aucun" else equipment_choice
    request_ticket = st.checkbox("Préparer un brouillon de ticket si pertinent", value=True)
    st.info(
        "Droits simulés :\n"
        "- tech_pompes : groupe pompes\n"
        "- resp_maintenance : pompes + compresseurs"
    )

# Zone principale : question et photo
question = st.text_area(
    "Posez votre question technique en français",
    placeholder="Ex : Que signifie le voyant orange fixe sur PMP-001 ?",
    height=90,
)
uploaded_image = st.file_uploader(
    "Photo d'équipement ou panneau de commande (optionnel)",
    type=["png", "jpg", "jpeg"],
)
if uploaded_image:
    st.image(uploaded_image, caption="Image importée", width=280)

if st.button("Analyser", type="primary", disabled=not question.strip()):
    image_bytes = uploaded_image.getvalue() if uploaded_image else None
    image_mime = uploaded_image.type if uploaded_image else "image/jpeg"

    with st.spinner("Recherche documentaire et consultation MCP en cours..."):
        result = maintidoc_agent.invoke(
            {
                "username": username,
                "question": question.strip(),
                "equipment_code": equipment_code,
                "request_ticket": request_ticket,
                "image_bytes": image_bytes,
                "image_mime": image_mime,
            }
        )
    st.session_state["last_result"] = result
    st.session_state["last_username"] = username
    st.session_state["draft_idempotency_key"] = f"ui-{uuid.uuid4().hex}"
    st.session_state["ticket_created"] = None

result = st.session_state.get("last_result")
if result:
    resp = result["response"]
    st.subheader("Réponse de l'assistant")

    if resp.status == "answered":
        st.success(resp.answer)
    elif resp.status == "needs_clarification":
        st.warning(resp.answer)
        if resp.clarification_question:
            st.write(f"**Clarification demandée :** {resp.clarification_question}")
    else:
        st.error(resp.answer)

    st.caption(f"Mode modèle : `{resp.model_mode}` | Prompt : `{resp.prompt_version}`")

    col1, col2 = st.columns(2)
    with col1:
        st.markdown("**Citations documentaires vérifiées**")
        if resp.citations:
            for c in resp.citations:
                st.write(
                    f"- `{c.document_id}` (version `{c.version}`, page **{c.page}**, élément `{c.element_id}`)"
                )
        else:
            st.write("Aucune citation disponible.")

    with col2:
        st.markdown("**Incertitudes et limites**")
        if resp.uncertainties:
            for u in resp.uncertainties:
                st.write(f"- {u}")
        else:
            st.write("Aucune incertitude signalée.")

    st.subheader(f"Historique MCP (appels utilisés : {result.get('mcp_calls', 0)}/3)")
    history = result.get("history", [])
    if history:
        st.dataframe(history, use_container_width=True)
    elif result.get("access_error"):
        st.error(result["access_error"])
    else:
        st.write("Aucun historique retourné pour cette demande.")

    # Validation humaine obligatoire avant creation du ticket
    draft = resp.proposed_action
    if draft:
        st.subheader("Brouillon de ticket (validation humaine requise)")
        st.warning("Aucun ticket n'a encore été créé. Vérifiez le contenu avant d'approuver.")

        edited_title = st.text_input("Titre du ticket", value=draft.title)
        edited_desc = st.text_area("Description du ticket", value=draft.description, height=110)

        if st.button("Approuver et créer le ticket"):
            active_user = st.session_state["last_username"]
            token = issue_approval_token(
                username=active_user,
                equipment_id=draft.equipment_code,
                title=edited_title,
                description=edited_desc,
            )
            try:
                created = create_ticket(
                    equipment_id=draft.equipment_code,
                    title=edited_title,
                    description=edited_desc,
                    approval_token=token,
                    username=active_user,
                    idempotency_key=st.session_state["draft_idempotency_key"],
                )
                st.session_state["ticket_created"] = created
            except (PermissionError, ValueError) as exc:
                st.error(f"Création refusée : {exc}")

        if st.session_state.get("ticket_created"):
            tc = st.session_state["ticket_created"]
            if tc.get("already_existed"):
                st.info(f"Ticket #{tc['id']} déjà créé (protection anti-doublon active).")
            else:
                st.success(f"Ticket #{tc['id']} créé avec succès sur {tc['equipment_id']}.")
