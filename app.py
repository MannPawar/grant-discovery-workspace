from __future__ import annotations

import json
from dataclasses import asdict

import streamlit as st

from grant_workspace.config import (
    APP_NAME,
    FOCUS_COUNTRIES,
    GRANT_SOURCES,
    LLM_PROVIDERS,
    MINIMUM_PASSING_SCORE,
    ORG_PROFILE,
)
from grant_workspace.corpus import load_uploaded_corpus
from grant_workspace.drafting import build_proposal_draft, parse_grant_prompt_sections
from grant_workspace.search import search_and_rank_grants
#import warnings
#warnings.filterwarnings("ignore", message=".*ignoring wrong pointing object.*")

ALL_COUNTRIES = [
    "Global / International",
    "Sub-Saharan Africa",
    "East Africa",
    "West Africa",
    "South Asia",
    "Southeast Asia",
    "Latin America & Caribbean",
    # ---- A ----
    "Afghanistan", "Albania", "Algeria", "Andorra", "Angola",
    "Antigua and Barbuda", "Argentina", "Armenia", "Australia", "Austria",
    "Azerbaijan",
    # ---- B ----
    "Bahamas", "Bahrain", "Bangladesh", "Barbados", "Belarus", "Belgium",
    "Belize", "Benin", "Bhutan", "Bolivia", "Bosnia and Herzegovina",
    "Botswana", "Brazil", "Brunei", "Bulgaria", "Burkina Faso", "Burundi",
    # ---- C ----
    "Cabo Verde", "Cambodia", "Cameroon", "Canada", "Central African Republic",
    "Chad", "Chile", "China", "Colombia", "Comoros", "Congo (Brazzaville)",
    "Congo (DRC)", "Costa Rica", "Croatia", "Cuba", "Cyprus",
    "Czech Republic",
    # ---- D ----
    "Denmark", "Djibouti", "Dominica", "Dominican Republic",
    # ---- E ----
    "Ecuador", "Egypt", "El Salvador", "Equatorial Guinea", "Eritrea",
    "Estonia", "Eswatini", "Ethiopia",
    # ---- F ----
    "Fiji", "Finland", "France",
    # ---- G ----
    "Gabon", "Gambia", "Georgia", "Germany", "Ghana", "Greece", "Grenada",
    "Guatemala", "Guinea", "Guinea-Bissau", "Guyana",
    # ---- H ----
    "Haiti", "Honduras", "Hungary",
    # ---- I ----
    "Iceland", "India", "Indonesia", "Iran", "Iraq", "Ireland", "Israel",
    "Italy",
    # ---- J ----
    "Jamaica", "Japan", "Jordan",
    # ---- K ----
    "Kazakhstan", "Kenya", "Kiribati", "Kuwait", "Kyrgyzstan",
    # ---- L ----
    "Laos", "Latvia", "Lebanon", "Lesotho", "Liberia", "Libya",
    "Liechtenstein", "Lithuania", "Luxembourg",
    # ---- M ----
    "Madagascar", "Malawi", "Malaysia", "Maldives", "Mali", "Malta",
    "Marshall Islands", "Mauritania", "Mauritius", "Mexico", "Micronesia",
    "Moldova", "Monaco", "Mongolia", "Montenegro", "Morocco", "Mozambique",
    "Myanmar",
    # ---- N ----
    "Namibia", "Nauru", "Nepal", "Netherlands", "New Zealand", "Nicaragua",
    "Niger", "Nigeria", "North Korea", "North Macedonia", "Norway",
    # ---- O ----
    "Oman",
    # ---- P ----
    "Pakistan", "Palau", "Palestine", "Panama", "Papua New Guinea",
    "Paraguay", "Peru", "Philippines", "Poland", "Portugal",
    # ---- Q ----
    "Qatar",
    # ---- R ----
    "Romania", "Russia", "Rwanda",
    # ---- S ----
    "Saint Kitts and Nevis", "Saint Lucia", "Saint Vincent and the Grenadines",
    "Samoa", "San Marino", "Sao Tome and Principe", "Saudi Arabia",
    "Senegal", "Serbia", "Seychelles", "Sierra Leone", "Singapore",
    "Slovakia", "Slovenia", "Solomon Islands", "Somalia", "South Africa",
    "South Korea", "South Sudan", "Spain", "Sri Lanka", "Sudan", "Suriname",
    "Sweden", "Switzerland", "Syria",
    # ---- T ----
    "Taiwan", "Tajikistan", "Tanzania", "Thailand", "Timor-Leste", "Togo",
    "Tonga", "Trinidad and Tobago", "Tunisia", "Turkey", "Turkmenistan",
    "Tuvalu",
    # ---- U ----
    "Uganda", "Ukraine", "United Arab Emirates", "United Kingdom",
    "United States", "Uruguay", "Uzbekistan",
    # ---- V ----
    "Vanuatu", "Vatican City", "Venezuela", "Vietnam",
    # ---- Y ----
    "Yemen",
    # ---- Z ----
    "Zambia", "Zimbabwe",
]

st.set_page_config(
    page_title=APP_NAME,
    layout="wide",
)

# Accent colors come from the organization profile, so rebranding the app is a
# config change rather than a CSS edit.
_BRAND_CSS = """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Outfit:wght@300;400;600;700&display=swap');

    html, body, [class*="css"] {
        font-family: 'Outfit', sans-serif !important;
    }

    /* Main background */
    .stApp {
        background-color: #FFFFFF;
    }

    /* Side bar styling */
    section[data-testid="stSidebar"] {
        background-color: #F9FAFB !important;
        border-right: 1px solid #E5E7EB !important;
    }

    /* Card styling for Grant Opportunities */
    div[data-testid="stVerticalBlock"] > div[style*="border: 1px solid"] {
        border: 1px solid #F3F4F6 !important;
        border-radius: 16px !important;
        padding: 24px !important;
        background-color: #FFFFFF !important;
        box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.05), 0 2px 4px -1px rgba(0, 0, 0, 0.03) !important;
        transition: transform 0.25s ease, box-shadow 0.25s ease, border-color 0.25s ease;
    }

    div[data-testid="stVerticalBlock"] > div[style*="border: 1px solid"]:hover {
        transform: translateY(-4px);
        box-shadow: 0 20px 25px -5px rgba(0, 0, 0, 0.1), 0 10px 10px -5px rgba(0, 0, 0, 0.04) !important;
        border-color: __BRAND__ !important;
    }

    /* Metric styling */
    [data-testid="stMetricValue"] {
        color: __BRAND__ !important;
        font-weight: 700 !important;
        font-size: 2rem !important;
    }

    [data-testid="stMetricLabel"] {
        color: #4B5563 !important;
        font-size: 0.85rem !important;
        font-weight: 600 !important;
        text-transform: uppercase;
        letter-spacing: 0.05em;
    }

    /* Button styling */
    .stButton > button {
        border-radius: 12px !important;
        font-weight: 600 !important;
        padding: 0.6rem 1.5rem !important;
        transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1) !important;
        border: 1px solid #E5E7EB !important;
    }

    /* Primary buttons */
    .stButton > button[kind="primary"] {
        background-color: __BRAND__ !important;
        color: white !important;
        border: none !important;
    }

    .stButton > button[kind="primary"]:hover {
        background-color: __BRAND_DARK__ !important;
        box-shadow: 0 10px 15px -3px rgba(79, 70, 229, 0.4) !important;
        transform: scale(1.02);
    }

    /* Secondary buttons */
    .stButton > button[kind="secondary"] {
        background-color: white !important;
        color: #1E1E1E !important;
    }

    .stButton > button[kind="secondary"]:hover {
        border-color: __BRAND__ !important;
        color: __BRAND__ !important;
        background-color: #EEF2FF !important;
    }

    /* Title and Header styling */
    h1, h2, h3 {
        color: #1E1E1E !important;
        font-weight: 700 !important;
        letter-spacing: -0.025em !important;
    }

    /* Captions and body text */
    .stMarkdown p, .stCaption {
        color: #4B5563 !important;
        line-height: 1.6 !important;
    }

    /* Horizontal divider */
    hr {
        margin: 2rem 0 !important;
        border-bottom: 1px solid #F3F4F6 !important;
    }

    /* Tooltip styling */
    div[data-testid="stTooltipIcon"] {
        color: __BRAND__ !important;
    }

    /* LinkedIn badge */
    .linkedin-badge {
        background: linear-gradient(135deg, #0077B5 0%, #0a66c2 100%);
        color: white;
        padding: 2px 8px;
        border-radius: 6px;
        font-size: 0.75rem;
        font-weight: 600;
        display: inline-block;
        margin-left: 6px;
        vertical-align: middle;
    }

    /* Cache badge */
    .cache-badge {
        background: linear-gradient(135deg, #6366f1 0%, #8b5cf6 100%);
        color: white;
        padding: 2px 8px;
        border-radius: 6px;
        font-size: 0.75rem;
        font-weight: 600;
        display: inline-block;
        margin-left: 6px;
        vertical-align: middle;
    }
    </style>
"""

st.markdown(
    _BRAND_CSS
    .replace("__BRAND__", ORG_PROFILE["brand_color"])
    .replace("__BRAND_DARK__", ORG_PROFILE["brand_color_dark"]),
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# Cached search helpers
# ---------------------------------------------------------------------------

@st.cache_data(show_spinner=False, ttl=3600)
def run_search(funding_goal: str, countries_key: str, llm_config_key: str) -> tuple:
    """
    Search against the default sources only (search.DEFAULT_SOURCES).

    These are read by the same AI agent as custom sources, so the sidebar LLM
    settings have to be passed through here. Without them the search silently
    falls back to a local Ollama default, which does not exist on Streamlit
    Cloud and yields zero grants.

    Cache key: funding_goal + countries + llm_config, so switching provider or
    model forces a fresh run instead of replaying a cached one.
    """
    countries = [c for c in countries_key.split("|") if c] if countries_key else []
    llm_config = json.loads(llm_config_key) if llm_config_key else {}
    return search_and_rank_grants(funding_goal, countries, llm_config=llm_config)


@st.cache_data(show_spinner=False, ttl=3600)
def run_agentic_search(
    funding_goal: str,
    countries_key: str,
    custom_sources_text: str,
    llm_config_key: str,
) -> tuple:
    """
    Search run ONLY against custom sources added by the user.
    Cache key includes llm_config and custom_sources so different settings
    produce different cached runs independently of the default search cache.
    """
    countries = [c for c in countries_key.split("|") if c] if countries_key else []
    llm_config = json.loads(llm_config_key) if llm_config_key else {}
    return search_and_rank_grants(
        funding_goal,
        countries,
        llm_config=llm_config,
        custom_sources=custom_sources_text,
        # Skip DEFAULT_SOURCES so this pass does not re-fetch what run_search
        # already covered, and skip the stored-grant merge so the same saved
        # grants are not merged in twice across the two passes.
        skip_default_sources=True,
        include_stored=False,
    )


@st.cache_data(show_spinner=False, ttl=3600)
def generate_draft_payload(
    opportunity_payload: dict, funding_goal: str, prompt_text: str, llm_config: dict
) -> dict:
    from grant_workspace.models import GrantOpportunity

    opportunity = GrantOpportunity(**opportunity_payload)
    draft = build_proposal_draft(
        opportunity, funding_goal, prompt_text=prompt_text, llm_config=llm_config
    )
    return asdict(draft)


@st.cache_data(show_spinner=False, ttl=3600)
def build_uploaded_corpus_payload(
    grant_app_files: tuple[tuple[str, bytes], ...],
    supporting_files: tuple[tuple[str, bytes], ...],
):
    return load_uploaded_corpus(list(grant_app_files), list(supporting_files))


# ---------------------------------------------------------------------------
# UI helpers
# ---------------------------------------------------------------------------

def _ollama_host(base_url: str) -> str:
    host = (base_url or "http://127.0.0.1:11434").strip().rstrip("/")
    if host.endswith("/v1"):
        host = host[:-3].rstrip("/")
    return host


@st.cache_data(show_spinner=False, ttl=60)
def ollama_models(base_url: str) -> list[str]:
    """Model tags this Ollama host actually has pulled.

    Ollama does not resolve a bare family name: asking for "llama3.2" when only
    "llama3.2:3b" is pulled returns 404. Listing what is really there beats
    guessing a default, and means nobody has to type a tag during a live demo.
    """
    import requests

    try:
        resp = requests.get(f"{_ollama_host(base_url)}/api/tags", timeout=3)
        if not resp.ok:
            return []
        return sorted(m["name"] for m in resp.json().get("models", []))
    except Exception:
        return []


@st.cache_data(show_spinner=False, ttl=60)
def ollama_reachable(base_url: str) -> bool:
    """Cheap liveness probe against an Ollama host."""
    import requests

    try:
        return requests.get(f"{_ollama_host(base_url)}/api/tags", timeout=3).ok
    except Exception:
        return False


def deployment_api_key(secret_name: str) -> str:
    """A provider key supplied by the deployment rather than typed by the visitor.

    Reading secrets raises rather than returning empty when no secrets file
    exists, which is the normal case for a local checkout, so this swallows that
    and reports "none configured".
    """
    if not secret_name:
        return ""
    try:
        return str(st.secrets.get(secret_name, "") or "").strip()
    except Exception:
        return ""


def describe_llm_config_problem(config: dict) -> str:
    """Return why the current LLM settings will produce no grants, or "" if fine.

    Every source is read by the AI agent, so an unreachable model means an empty
    results list. Saying so up front beats letting the user guess whether the
    search found nothing or never ran.
    """
    provider = config.get("provider", "")
    if provider == "Ollama (Local)":
        if not config.get("model_name", "").strip():
            return "No Ollama model name is set, so no source can be read. Enter one in the sidebar."
        base = config.get("base_url", "").strip() or "http://127.0.0.1:11434"
        if not ollama_reachable(base):
            return (
                f"Cannot reach Ollama at `{base}`, so no source can be read and the search will "
                "return nothing. Start Ollama locally, point the base URL at a tunnel, or pick a "
                "hosted provider in the sidebar."
            )
        return ""
    if not config.get("api_key", "").strip():
        return (
            f"No {provider} API key entered, so no source can be read and the search will return "
            "nothing. Add a key in the sidebar."
        )
    return ""


def render_search_audit(source_records: list) -> None:
    st.subheader("Search audit")
    columns = st.columns(3)
    for idx, record in enumerate(source_records):
        with columns[idx % 3]:
            st.markdown(f"**{record.source_name}**")
            st.caption(record.query)
            st.write(f"{record.result_count} result(s)")
            if record.notes:
                st.caption(record.notes)


def toggle_bookmark(grant):
    grant.is_bookmarked = not grant.is_bookmarked
    try:
        from grant_workspace.cloud_store import GrantCloudStore
        GrantCloudStore().upsert(grant)
    except Exception as e:
        st.error(f"Failed to toggle bookmark: {e}")


def render_opportunity_card(index: str | int, opportunity, funding_goal: str) -> None:
    with st.container(border=True):
        left, right = st.columns([5, 1])
        with left:
            source_label = opportunity.source_name
            if "LinkedIn" in opportunity.source_name:
                st.markdown(
                    f'<span style="color:#6B7280;font-size:0.8rem;">{source_label}</span>'
                    f'<span class="linkedin-badge">LinkedIn</span>',
                    unsafe_allow_html=True,
                )
            elif getattr(opportunity, "from_store", False):
                # Found by an earlier run and re-ranked against the current goal,
                # not fetched live on this run. The badge keeps that visible so
                # nobody treats a months-old deadline as freshly confirmed.
                st.markdown(
                    f'<span style="color:#6B7280;font-size:0.8rem;">{source_label}</span>'
                    f'<span class="cache-badge">From earlier run</span>',
                    unsafe_allow_html=True,
                )
            else:
                st.caption(source_label)
            st.markdown(f"### {opportunity.title}")
        with right:
            st.metric("Score", opportunity.total_score)

        st.write(opportunity.summary)

        meta1, meta2, meta3 = st.columns(3)
        meta1.metric("Deadline", opportunity.deadline)
        meta2.metric("Funding", opportunity.funding_amount)
        meta3.metric("Eligibility", opportunity.eligibility)

        if opportunity.ranking_notes:
            st.markdown("**Why it ranked well**")
            for note in opportunity.ranking_notes:
                st.write(f"- {note}")

        if opportunity.source_url:
            st.link_button("Open source page", opportunity.source_url, use_container_width=True)
        btn_col1, btn_col2 = st.columns(2)
        with btn_col1:
            if st.button("Generate writeup", key=f"draft-{index}", use_container_width=True):
                st.session_state["selected_grant_dict"] = asdict(opportunity)
                st.session_state["selected_goal"] = funding_goal
                st.success(
                    "✅ Grant selected! Click the **✏️ Proposal Workspace** tab at the top of the page to generate the draft."
                )
        with btn_col2:
            bookmark_label = (
                "🔖 Remove Bookmark"
                if getattr(opportunity, "is_bookmarked", False)
                else "🔖 Save Bookmark"
            )
            st.button(
                bookmark_label,
                key=f"bookmark-{index}",
                on_click=toggle_bookmark,
                args=(opportunity,),
                use_container_width=True,
            )


def _grounding_chunk_count(custom_corpus) -> int:
    """How many document chunks the drafter could actually retrieve from."""
    if custom_corpus is not None:
        return len(custom_corpus)
    try:
        from grant_workspace.corpus import load_corpus
        return len(load_corpus())
    except Exception:
        return 0


def render_draft(
    selected_opportunity, funding_goal: str, prompt_text: str, llm_config: dict, custom_corpus=None
) -> None:
    st.subheader("Proposal workspace")

    # Refuse to draft with nothing to draft from.
    #
    # With an empty corpus this path is zero-shot generation, and a model asked
    # to write a grant application with no evidence does not decline: it invents
    # the evidence. A measured run produced "92% of program participants report
    # improved academic performance", a named reserve fund, and a citation to a
    # 2023 impact report that does not exist, all under the organization's name
    # and formatted for submission to a funder.
    #
    # Extraction already refuses to guess deadlines and award amounts. Drafting
    # needs the same guarantee, and more urgently: a wrong deadline wastes an
    # afternoon, a fabricated outcome statistic sent to a funder is misconduct.
    if _grounding_chunk_count(custom_corpus) == 0:
        st.error(
            "**No source documents loaded, so there is nothing to ground a draft in.**\n\n"
            "This workspace writes from your organization's own past applications and "
            "supporting material. With an empty corpus it would have to invent the "
            "specifics — impact figures, past programs, budget history — and it would "
            "present them as fact, in a document addressed to a funder."
        )
        st.markdown(
            "**To continue, add documents either way:**\n\n"
            "- Upload PDFs under **Private source docs** in the sidebar, or\n"
            f"- Drop PDFs into `corpus/applications/` (past applications, weighted "
            f"higher in retrieval) and `corpus/supporting/` (impact reports, "
            f"evaluations, decks), then click **Reload Document Corpus**."
        )
        st.caption(
            "Past applications outrank supporting material, so language that has "
            "already been through a funder's review is preferred over language "
            "written for marketing."
        )
        return

    payload = {
        "title": selected_opportunity.title,
        "source_name": selected_opportunity.source_name,
        "source_url": selected_opportunity.source_url,
        "search_url": selected_opportunity.search_url,
        "summary": selected_opportunity.summary,
        "deadline": selected_opportunity.deadline,
        "funding_amount": selected_opportunity.funding_amount,
        "eligibility": selected_opportunity.eligibility,
        "location": selected_opportunity.location,
        "status": selected_opportunity.status,
        "opportunity_id": selected_opportunity.opportunity_id,
        "raw_text": selected_opportunity.raw_text,
        "ranking_notes": selected_opportunity.ranking_notes,
        "scoring_breakdown": selected_opportunity.scoring_breakdown,
        "total_score": selected_opportunity.total_score,
    }

    from grant_workspace.drafting import UngroundedDraftError

    try:
        with st.spinner("Grounding the draft with past applications and supporting materials..."):
            if custom_corpus is None:
                draft = generate_draft_payload(payload, funding_goal, prompt_text, llm_config)
            else:
                from grant_workspace.models import GrantOpportunity

                opportunity = GrantOpportunity(**payload)
                draft = asdict(
                    build_proposal_draft(
                        opportunity,
                        funding_goal,
                        corpus_chunks=custom_corpus,
                        prompt_text=prompt_text,
                        llm_config=llm_config,
                    )
                )
    except UngroundedDraftError as exc:
        # The check above should have caught this; this is the backstop for a
        # corpus that empties between the check and the call.
        st.error(f"**Cannot draft without source documents.**\n\n{exc}")
        return

    if draft.get("combined_longform_draft"):
        st.markdown("**Generated Application Draft**")
        st.text_area(
            "Copy your draft from here or download it below:",
            value=draft["combined_longform_draft"],
            height=600,
            key=f"combined-draft-{selected_opportunity.title}",
        )
        st.download_button(
            "Download Draft as Markdown",
            data=draft["combined_longform_draft"],
            file_name="grant_application_draft.md",
            mime="text/markdown",
            use_container_width=True,
        )

    st.markdown("---")
    with st.expander("View Source Grounding Excerpts Used"):
        for highlight in draft["source_highlights"]:
            with st.container(border=True):
                st.markdown(f"**{highlight['source_file']}**")
                caption_parts = [highlight["collection"]]
                if highlight.get("section_title"):
                    caption_parts.append(highlight["section_title"])
                if highlight.get("page_span"):
                    caption_parts.append(f"pp. {highlight['page_span']}")
                st.caption(" | ".join(caption_parts))
                st.write(highlight["excerpt"])


def render_cache_browser() -> None:
    """Full browseable view of every grant saved in the shared store."""
    try:
        from grant_workspace.vector_store import GrantVectorStore
        store = GrantVectorStore()
        all_grants = store.load_all()
    except Exception as exc:
        st.error(f"Could not load grant cache: {exc}")
        return

    total = len(all_grants)
    if total == 0:
        st.info(
            "The grant cache is empty. Run a search at least once to populate it — "
            "every result is automatically saved here for future reference."
        )
        return

    st.markdown(f"**{total} grants stored** in the local cache across all past searches.")

    filter_col1, filter_col2, filter_col3 = st.columns([3, 2, 2])
    with filter_col1:
        keyword = st.text_input(
            "🔍 Filter by keyword",
            placeholder="e.g. education, Gates, youth...",
            key="cache_keyword_filter",
        )
    with filter_col2:
        all_sources = sorted({g.source_name for g in all_grants})
        selected_sources = st.multiselect(
            "Filter by source",
            options=all_sources,
            default=[],
            key="cache_source_filter",
            placeholder="All sources",
        )
    with filter_col3:
        sort_by = st.selectbox(
            "Sort by",
            options=["Score (high → low)", "Score (low → high)", "Source A→Z", "Title A→Z"],
            key="cache_sort_by",
        )

    filtered = all_grants
    if keyword.strip():
        kw = keyword.strip().lower()
        filtered = [
            g for g in filtered
            if kw in g.title.lower()
            or kw in g.summary.lower()
            or kw in g.source_name.lower()
            or kw in g.eligibility.lower()
            or kw in g.deadline.lower()
        ]
    if selected_sources:
        filtered = [g for g in filtered if g.source_name in selected_sources]

    if sort_by == "Score (high → low)":
        filtered.sort(key=lambda g: g.total_score, reverse=True)
    elif sort_by == "Score (low → high)":
        filtered.sort(key=lambda g: g.total_score)
    elif sort_by == "Source A→Z":
        filtered.sort(key=lambda g: g.source_name.lower())
    else:
        filtered.sort(key=lambda g: g.title.lower())

    if not filtered:
        st.warning("No cached grants match the current filters.")
        return

    st.caption(f"Showing **{len(filtered)}** of {total} cached grants")
    st.divider()

    for idx, grant in enumerate(filtered):
        render_opportunity_card(f"cache-{idx}", grant, "")


def render_bookmarks_browser() -> None:
    try:
        from grant_workspace.cloud_store import GrantCloudStore
        store = GrantCloudStore()
        books = store.get_bookmarked_grants()
    except Exception as exc:
        st.error(f"Could not load bookmarks: {exc}")
        return

    if not books:
        st.info("You haven't bookmarked any grants yet.")
        return

    st.markdown(f"**{len(books)} Bookmarked Grants**")
    for idx, grant in enumerate(books):
        render_opportunity_card(f"book-{idx}", grant, "Bookmarked Grant")


def render_linkedin_import_sidebar() -> None:
    """LinkedIn manual grant import panel in the sidebar."""
    with st.expander("🔗 LinkedIn Grant Import", expanded=False):
        st.caption(
            "Paste a LinkedIn post URL **or** the full post text below. "
            "The app will extract the grant details and save them to the shared "
            "store, where the whole team can find them in the Grant Cache tab."
        )
        linkedin_input = st.text_area(
            "LinkedIn post URL or text",
            height=160,
            key="linkedin_paste_input",
            placeholder=(
                "Paste the LinkedIn post URL here, or copy/paste the full post text.\n\n"
                "Example:\nhttps://www.linkedin.com/posts/...\n\n"
                "Or paste the post body directly if the URL requires login."
            ),
        )
        if st.button("Import LinkedIn Grant", key="linkedin_import_btn", type="primary"):
            raw = linkedin_input.strip()
            if not raw:
                st.warning("Please paste a LinkedIn URL or post text first.")
            else:
                with st.spinner("Parsing and storing grant from LinkedIn post..."):
                    try:
                        from grant_workspace.linkedin_pipeline import parse_linkedin_post
                        from grant_workspace.search import rank_opportunity
                        from grant_workspace.vector_store import GrantVectorStore

                        opportunity = parse_linkedin_post(raw)
                        if opportunity is None:
                            st.error(
                                "Could not extract enough information from the post. "
                                "Try pasting more of the post body."
                            )
                        else:
                            rank_opportunity(opportunity, f"{ORG_PROFILE['domain_label']} grant")
                            store = GrantVectorStore()
                            store.upsert(opportunity)
                            st.success(
                                f"✅ **'{opportunity.title[:80]}'** saved.\n\n"
                                f"Find it in the Grant Cache tab. "
                                f"Total stored grants: **{store.count()}**"
                            )
                            run_search.clear()
                    except Exception as exc:
                        st.error(f"Import failed: {exc}")


# ---------------------------------------------------------------------------
# Page layout
# ---------------------------------------------------------------------------

st.title(APP_NAME)
st.caption(f"Configured for **{ORG_PROFILE['organization_name']}**")
st.write(
    "Runs a broad search first, then ranks opportunities against the organization's "
    "mission and program fit. Grants found by earlier runs are re-ranked against your "
    "current funding goal and merged in, so each run builds on what was already found."
)

with st.sidebar:
    st.header("Step-by-Step Workflow")
    if "current_step" not in st.session_state:
        st.session_state["current_step"] = "1. Discovery Workspace"

    if st.session_state["current_step"] == "1. Discovery Workspace":
        st.success("**Step 1:** Discovery Workspace")
        st.write("Step 2: Proposal Workspace")
    else:
        st.write("Step 1: Discovery Workspace")
        st.success("**Step 2:** Proposal Workspace")

    st.divider()

    st.header("Sources")
    st.caption(
        "Every source, default or custom, is read by the AI agent using the LLM "
        "settings below. Configure a reachable model before searching."
    )

    # ---- Default sources list ----
    _searchable = [s for s in GRANT_SOURCES if s.get("searchable", True) and s.get("url_template")]
    _responsive = [s for s in _searchable if s.get("query_responsive")]
    _standing = [s for s in _searchable if not s.get("query_responsive")]
    _reference_only = [s for s in GRANT_SOURCES if s not in _searchable]

    def _source_line(source: dict) -> str:
        note = source.get("note", "")
        label = f"[{source['name']}]({source['base_url']})"
        if note:
            label += f" _{note}_"
        return f"- {label}"

    with st.expander(f"Default sources ({len(_searchable)} searched)", expanded=False):
        st.caption(f"**Searched by your funding goal ({len(_responsive)})**")
        for source in _responsive:
            st.markdown(_source_line(source))
        st.caption(
            f"**Standing listings ({len(_standing)})** — scanned every run, but these "
            "pages return the same content whatever you search for."
        )
        for source in _standing:
            st.markdown(_source_line(source))
        if _reference_only:
            st.caption(f"**Reference only ({len(_reference_only)})** — never fetched.")
            for source in _reference_only:
                st.markdown(_source_line(source))

    # ---- Custom sources ----
    st.subheader("➕ Add custom sources")
    st.caption("URLs added here are searched in addition to the default sources.")
    custom_sources_text = st.text_area(
        "Add your own funder URLs",
        height=140,
        key="custom_sources_text",
        help=(
            "One source per line. Either a plain URL, or 'Name | URL'. "
            "Use {q} as a placeholder for the funding goal in search URLs.\n\n"
            "Examples:\n"
            "  https://www.macfound.org/grants\n"
            "  Skoll | https://skoll.org/news/?s={q}"
        ),
        placeholder="https://www.example-funder.org/grants\nMy Funder | https://example.org/search?q={q}",
    )
    parsed_custom_count = 0
    if custom_sources_text.strip():
        try:
            from grant_workspace.search import parse_custom_sources as _parse_custom
            parsed_custom_count = len(_parse_custom(custom_sources_text))
        except Exception:
            parsed_custom_count = 0
        if parsed_custom_count:
            st.caption(f"✅ {parsed_custom_count} custom source(s) will be scanned by AI agent.")
        else:
            st.caption("⚠️ No valid sources detected. Each line needs a full https:// URL.")

    st.divider()

    # ---- LinkedIn Import ----
    render_linkedin_import_sidebar()

    st.divider()
    st.subheader("Private source docs")
    st.caption(
        "If the app is deployed without a bundled corpus, upload documents here so writeups can still be grounded "
        "in real past applications and supporting reports."
    )

    st.divider()
    st.subheader("LLM Configuration")

    # A hosted instance is meant to work with no setup by the visitor, which is
    # only possible if the deployment supplies the credential. Locally these are
    # unset and the app uses Ollama, so nothing leaves the machine.
    provider_names = list(LLM_PROVIDERS)
    default_provider_index = 0
    if not ollama_reachable("http://127.0.0.1:11434"):
        hosted = next(
            (
                i
                for i, name in enumerate(provider_names)
                if name != "Ollama (Local)"
                and deployment_api_key(LLM_PROVIDERS[name].get("secret_name", ""))
            ),
            None,
        )
        if hosted is not None:
            default_provider_index = hosted

    llm_provider = st.selectbox("LLM Provider", provider_names, index=default_provider_index)
    provider_spec = LLM_PROVIDERS[llm_provider]

    api_key = ""
    model_name = ""
    base_url = ""
    if llm_provider == "Ollama (Local)":
        base_url = st.text_input("Ollama Base URL", value="http://127.0.0.1:11434")
        available = ollama_models(base_url)
        if available:
            # Pick from what is actually pulled. A bare family name 404s in
            # Ollama unless that exact tag exists.
            default_index = next(
                (i for i, m in enumerate(available)
                 if m.startswith(provider_spec["default_model"])),
                0,
            )
            model_name = st.selectbox("Ollama Model", available, index=default_index)
        else:
            model_name = st.text_input("Ollama Model Name", value=provider_spec["default_model"])
            st.caption(
                "Could not reach Ollama to list models, so this is a free-text field. "
                "Use the exact tag, for example `llama3.2:3b`."
            )
        st.caption("Change the base URL if you're connecting through a tunnel such as ngrok.")
    else:
        preset_key = deployment_api_key(provider_spec.get("secret_name", ""))
        typed_key = st.text_input(
            f"{llm_provider} API Key",
            type="password",
            help="Leave blank to use the key this deployment was configured with, if any.",
        )
        api_key = typed_key.strip() or preset_key
        if preset_key and not typed_key.strip():
            st.caption("✅ Using the key configured for this deployment. No account needed.")
        model_name = st.text_input("Model Name", value=provider_spec["default_model"])
        # The paper states the interface makes the cloud trade-off explicit
        # rather than defaulting to a cloud provider silently. A hosted
        # instance has no local model, so it must preselect one; this is where
        # that choice is stated, next to the control that makes it.
        st.warning(
            f"**This uses a cloud model ({llm_provider}).** Grant pages, your funding goal, "
            "and the text of any documents you upload are sent to that provider. For fully "
            "private operation, run the app on your own machine with Ollama, where nothing "
            "leaves the computer."
        )

    # The SDK for each provider is imported lazily inside call_llm, so a missing
    # package surfaces only when someone picks it. Check up front instead.
    try:
        __import__(provider_spec["module"])
    except ImportError:
        st.error(
            f"{llm_provider} needs the `{provider_spec['module']}` package, which is not "
            "installed. Run `pip install -r requirements.txt`."
        )

    llm_config = {
        "provider": llm_provider,
        "api_key": api_key,
        "model_name": model_name,
        "base_url": base_url,
    }
    st.divider()

    uploaded_grant_apps = st.file_uploader(
        "Past applications (PDF)",
        type=["pdf"],
        accept_multiple_files=True,
    )
    uploaded_supporting_docs = st.file_uploader(
        "Supporting documents (PDF)",
        type=["pdf"],
        accept_multiple_files=True,
    )
    custom_prompt_text = st.text_area(
        "Optional application questions / RFP prompt",
        value="",
        height=180,
        help="Paste the actual grant questions or application prompt here for better section-by-section retrieval.",
    )
    if custom_prompt_text.strip():
        preview_grant = {
            "title": "Prompt Preview",
            "source_name": "Prompt Preview",
            "source_url": "https://example.com",
            "search_url": "https://example.com",
            "summary": custom_prompt_text,
        }
        from grant_workspace.models import GrantOpportunity

        preview_sections = parse_grant_prompt_sections(
            GrantOpportunity(**preview_grant), prompt_text=custom_prompt_text
        )
        if preview_sections:
            st.caption(f"Detected {len(preview_sections)} application section(s)")
            for section in preview_sections[:5]:
                st.write(f"- {section['title']}")

    st.divider()
    from grant_workspace.corpus import load_corpus
    try:
        loaded = len(load_corpus())
        st.caption(f"📚 {loaded} document chunks loaded from the corpus folder")
    except Exception as e:
        st.caption(f"📚 Corpus error: {e}")

    if st.button(
        "Reload Document Corpus",
        use_container_width=True,
        help="Clears memory to scan for newly added PDFs in the repository",
    ):
        st.cache_data.clear()
        try:
            load_corpus.cache_clear()
        except Exception:
            pass
        st.rerun()


# ---------------------------------------------------------------------------
# Main content — four tabs
# ---------------------------------------------------------------------------

# Tab names match the two components the paper names, so a reader following the
# write-up sees the same vocabulary on screen.
tab_search, tab_proposal, tab_cache, tab_bookmarks = st.tabs(
    ["🔍 Discovery Workspace", "✏️ Proposal Workspace", "🗄️ Grant Cache", "🔖 Bookmarks"]
)

# ---- TAB 4: Bookmarks ----
with tab_bookmarks:
    st.subheader("Your Bookmarked Grants")
    st.write("Grants you have saved for later review or drafting.")
    render_bookmarks_browser()

# ---- TAB 3: Browse Cache ----
with tab_cache:
    st.subheader("Grant Cache")
    st.write(
        "Every grant discovered by any past search — or imported via LinkedIn — is stored here. "
        "Browse, filter, and sort without running a new scrape."
    )
    render_cache_browser()

# ---- TAB 1: Search & Rank ----
with tab_search:
    default_goal = st.session_state.get("funding_goal", "")
    funding_goal = st.text_area(
        "Current funding goal",
        value=default_goal,
        height=120,
        help="Describe what you want funded so the app can search broadly and rank rigorously.",
        placeholder="e.g. after-school education programs in underserved communities",
        key="global_funding_goal_input",
    )

    st.markdown("**Country / Region Filter**")
    selected_countries = st.multiselect(
        "Focus search on specific countries where the organization operates",
        options=ALL_COUNTRIES,
        default=["Global / International"],
        help=(
            "'Global / International' applies no geographic filter. "
            "Selecting specific countries drops grants that mention none of them and "
            "boosts those that do; keep 'Global / International' selected alongside "
            "them to boost without dropping anything. "
            "Countries are passed to the extraction agent as relevance hints, but they "
            "do not change which pages get fetched."
        ),
        key="country_filter",
    )

    col_search, col_status = st.columns([2, 3])
    with col_search:
        search_clicked = st.button("Run grant search", type="primary", use_container_width=True)

    with col_status:
        try:
            from grant_workspace.vector_store import GrantVectorStore
            _store = GrantVectorStore()
            _count = _store.count()
            if _count > 0:
                st.info(
                    f"🗄️ **{_count}** grants saved in the shared store — re-ranked "
                    "against your goal and included in every search.",
                    icon=None,
                )
            else:
                st.caption("🗄️ Grant store is empty — it fills up after the first search.")
        except Exception:
            st.caption("Grant cache not yet initialized.")

    # Shown on load, not after the first run. On a hosted deployment the default
    # provider (local Ollama) is unreachable by definition, so a first-time
    # visitor would otherwise start a search, wait through every source, and get
    # an empty list with no explanation. The end user is not expected to install
    # anything, so the interface has to say what to pick.
    startup_problem = describe_llm_config_problem(llm_config)
    if startup_problem:
        st.warning(startup_problem)

    if search_clicked:
        if funding_goal.strip():
            st.session_state["funding_goal"] = funding_goal
            st.session_state["selected_goal"] = funding_goal
            st.session_state["selected_countries"] = selected_countries
            st.session_state["selected_grant_dict"] = None
            st.session_state["current_step"] = "1. Discovery Workspace"
            # Clear both caches so a fresh run is always performed
            run_search.clear()
            run_agentic_search.clear()
        else:
            st.warning("Please enter a funding goal to run a search.")

    goal_for_run = st.session_state.get("funding_goal", "").strip()
    countries_for_run = st.session_state.get("selected_countries", ["Global / International"])

    if goal_for_run:
        countries_key = "|".join(sorted(countries_for_run))

        # Both passes are agent-driven, so both need the sidebar LLM settings.
        # Serialized once here and reused as part of both cache keys.
        llm_config_key = json.dumps(
            {
                "provider": llm_config.get("provider", ""),
                "model_name": llm_config.get("model_name", ""),
                "base_url": llm_config.get("base_url", ""),
                "api_key": llm_config.get("api_key", ""),
            },
            sort_keys=True,
        )

        # (The same check runs on page load above, so it is not repeated here.)

        # ------------------------------------------------------------------
        # 1. Default sources
        # ------------------------------------------------------------------
        with st.spinner("Reading default sources and ranking matches..."):
            opportunities, source_records = run_search(
                goal_for_run, countries_key, llm_config_key
            )

        # ------------------------------------------------------------------
        # 2. Custom sources — ONLY runs when the user has added some
        # ------------------------------------------------------------------
        custom_sources_for_run = custom_sources_text.strip()
        if custom_sources_for_run:
            with st.spinner(
                f"AI agent reading {parsed_custom_count} custom source(s) and extracting grant opportunities..."
            ):
                try:
                    custom_opportunities, custom_source_records = run_agentic_search(
                        goal_for_run,
                        countries_key,
                        custom_sources_for_run,
                        llm_config_key,
                    )
                    # Merge — deduplicate by source_url so cached grants don't double-appear
                    existing_urls = {o.source_url for o in opportunities}
                    new_custom = [o for o in custom_opportunities if o.source_url not in existing_urls]
                    opportunities = opportunities + new_custom
                    source_records = source_records + custom_source_records
                    # Re-sort the merged list by score descending
                    opportunities.sort(key=lambda o: o.total_score, reverse=True)
                except Exception as exc:
                    st.warning(f"Custom source agentic search encountered an error: {exc}")

        render_search_audit(source_records)

        st.subheader("Ranked grants")
        if selected_countries and "Global / International" not in selected_countries:
            st.caption(f"🌍 Filtered & boosted for: **{', '.join(selected_countries)}**")

        if not opportunities:
            st.warning("No grants scored above the threshold on this run. Try broadening the funding goal.")
        for index, opportunity in enumerate(opportunities):
            render_opportunity_card(index, opportunity, goal_for_run)

# ---- TAB 2: Proposal Workspace ----
with tab_proposal:
    goal_for_draft = st.session_state.get("global_funding_goal_input", "").strip()
    selected_grant_dict = st.session_state.get("selected_grant_dict")

    uploaded_corpus = None
    if uploaded_grant_apps or uploaded_supporting_docs:
        grant_app_payload = tuple((file.name, file.getvalue()) for file in uploaded_grant_apps)
        supporting_payload = tuple((file.name, file.getvalue()) for file in uploaded_supporting_docs)
        uploaded_corpus = build_uploaded_corpus_payload(grant_app_payload, supporting_payload)

    if not selected_grant_dict:
        st.subheader("Proposal workspace")
        st.info("Select a grant and click 'Generate writeup' to open it here.")
    elif not goal_for_draft:
        st.warning(
            "⚠️ **Missing Funding Goal:** Please go to the 'Discovery Workspace' tab and type in your "
            "Current funding goal. The AI needs to know what you are pitching in order to generate a custom proposal!"
        )
    else:
        from grant_workspace.models import GrantOpportunity

        render_draft(
            GrantOpportunity(**selected_grant_dict),
            goal_for_draft,
            custom_prompt_text,
            llm_config,
            custom_corpus=uploaded_corpus,
        )
