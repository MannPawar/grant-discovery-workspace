from __future__ import annotations

from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
CORPUS_ROOT = BASE_DIR / "corpus"
GRANT_APPS_DIR = CORPUS_ROOT / "applications"
SUPPORTING_DOCS_DIR = CORPUS_ROOT / "supporting"

MINIMUM_PASSING_SCORE = 0.0
MAX_RESULTS = 20

# How many previously discovered grants to pull from the shared store and
# re-rank against the current funding goal on each search. Ranking is cheap
# string work, so the real cost is one HTTP round trip; raise it if the store
# grows past this and you want older finds to keep surfacing.
MAX_STORE_CANDIDATES = 500

# Drop stored grants that have visibly closed before merging them into results:
# a status saying closed, or a parseable deadline now in the past. Deadlines are
# free text, so parsing is best effort and anything unparseable counts as
# unknown rather than expired. Rolling and ongoing deadlines never expire.
# Set False to see everything the store holds regardless of age.
DROP_EXPIRED_STORED_GRANTS = True

# Hide grants found live whose own listing shows a passed deadline or a closed
# status. Some sources keep old calls online indefinitely: an audit of live
# results found 3 of 5 extracted dated deadlines had already passed, one from
# 2019. Rolling and unparseable deadlines are never treated as passed, and an
# ambiguous date like 06/10/2026 only counts if both day/month readings are past.
DROP_EXPIRED_LIVE_GRANTS = True

# Also drop stored grants first recorded more than this many days ago, whatever
# their deadline says. This is the backstop for the common case of a grant whose
# deadline never parsed ("Unknown", "See post"), which deadline checking alone
# can never retire. Set to 0 to disable age-based dropping.
MAX_STORED_GRANT_AGE_DAYS = 365

# Fit-scoring weights. Each factor is scored 0-10 and the total is the weighted
# sum, so the weights must sum to 1.0; a check below refuses to start otherwise.
#
# Retune these for your own organization; nothing else in the code needs to
# change. Geographic eligibility is not only a weight: when specific countries
# are selected, a grant mentioning none of them is removed outright regardless
# of its score.
SCORING_WEIGHTS: dict[str, float] = {
    "goal_alignment": 0.26,      # overlap with the funding goal typed for this search
    "mission_alignment": 0.22,   # overlap with the organization's standing priorities
    "applicant_fit": 0.14,       # eligibility language matching applicant_type
    "evidence_alignment": 0.12,  # outcome language typical of the organization's domain
    "deadline_quality": 0.10,    # known and open, rolling, or closed
    "funding_level": 0.08,       # award size
    "location_alignment": 0.08,  # match against the selected operating area
}

_weight_total = round(sum(SCORING_WEIGHTS.values()), 6)
if _weight_total != 1.0:
    raise ValueError(
        f"SCORING_WEIGHTS must sum to 1.0, got {_weight_total}. Scores are on a 0-10 "
        "scale and the weighted sum is shown to users as that same scale."
    )

# Context window requested from Ollama, in tokens.
#
# Ollama ignores a model's advertised context length and serves everything with
# a small default (4096) unless the request asks for more. It does not warn, and
# `ollama show` reports the model's capability rather than what is being served;
# `ollama ps` reports the truth. At 4096 the extraction prompts leave so little
# room that reasoning models (deepseek-r1 and friends) exhaust the window on
# their <think> block before emitting any JSON, and the manual-mode prompt
# overruns it outright and comes back as HTTP 400. Both present as the model
# being incapable, which it is not.
#
# 16384 fits the manual-mode prompt with room for a reasoning preamble. Raise it
# for long drafting runs; lower it if a larger model will not fit in VRAM
# alongside the bigger KV cache.
OLLAMA_NUM_CTX = 16384


# ---------------------------------------------------------------------------
# Product identity
# ---------------------------------------------------------------------------
# The name of the tool itself, which is distinct from the organization using it.
# One product serves many applicant profiles, so this does not change when
# ORG_PROFILE does. Edit only if you fork the project under a different name.

APP_NAME = "Grant Central Station"
APP_ABBREVIATION = "GCS"
APP_TAGLINE = "Grant discovery and proposal drafting in one workspace"


# ===========================================================================
# ORGANIZATION PROFILE
# ===========================================================================
# This is the only block you need to edit to point the tool at a different
# organization. Every mission-specific term the system uses lives here:
# ranking vocabulary, retrieval phrase bonuses, prompt framing, and UI text.
# Nothing downstream hardcodes a domain.
#
# The values below are neutral placeholders. Replace them with your own before
# running a real search, or the ranking will score generic language rather
# than language relevant to your work.
# ===========================================================================

ORG_PROFILE = {
    # Shown in the page title, in prompts, and in generated drafts.
    "organization_name": "Example Nonprofit",

    # Used mid-sentence in generated prose, e.g. "how the organization delivers".
    "short_name": "the organization",

    # One or two sentences. Injected into every drafting and extraction prompt.
    "mission": (
        "Expand access to essential services and education for underserved "
        "communities."
    ),

    # A short noun phrase naming the problem domain. Used as a fallback
    # wherever no funding goal has been entered.
    "domain_label": "community access and education",

    # Interface accent colors.
    "brand_color": "#4F46E5",
    "brand_color_dark": "#4338CA",

    # Weighted into the "mission alignment" ranking subscore. Broad thematic
    # terms a funder might use to describe work like yours.
    "funding_priorities": [
        "community programs",
        "education access",
        "health access",
        "youth empowerment",
        "capacity building",
        "advocacy",
        "service delivery",
        "training and education",
        "underserved communities",
        "low income communities",
        "equity",
        "sustainable development",
        "program evaluation",
        "community outreach",
    ],

    # Places you operate. Matched against opportunity text for the location
    # subscore. Include regions as well as countries.
    "program_footprint": [
        "United States",
        "global",
        "international",
    ],

    # What kind of applicant you are, phrased as a funder would. Injected into
    # extraction and drafting prompts and into source queries that use {a}.
    "applicant_type": "nonprofit organization",

    # Terms signalling that an opportunity is open to your applicant type. These
    # drive the applicant-fit score directly, so keep them to eligibility
    # signals, not topic words.
    #
    # Swap these to retarget the tool at a different kind of applicant:
    #   academic research  "principal investigator", "university", "faculty",
    #                      "academic institution", "research institution"
    #   small business     "small business", "SBIR", "STTR", "for-profit",
    #                      "startup", "early-stage company"
    #   individual         "individual artist", "fellowship", "independent
    #                      scholar", "practitioner", "sole applicant"
    #   government / muni  "local government", "municipality", "public agency",
    #                      "tribal government", "school district"
    "eligibility_terms": [
        "nonprofit",
        "not-for-profit",
        "501(c)(3)",
        "NGO",
        "charitable organization",
        "civil society",
    ],

    # Single words weighted into mission alignment, and passed to the
    # extraction agent as relevance hints.
    "keywords": [
        "community",
        "education",
        "health",
        "equity",
        "access",
        "nonprofit",
        "training",
        "youth",
        "families",
        "outreach",
        "advocacy",
        "capacity",
        "program",
        "services",
    ],

    # Each phrase present in an opportunity adds to the "evidence alignment"
    # subscore. Keep these close to how funders describe outcomes in your area.
    "evidence_phrases": [
        "education",
        "health",
        "community",
        "equity",
        "access",
        "training",
        "youth",
        "families",
        "outreach",
        "capacity",
        "wellbeing",
    ],

    # Phrases that earn a retrieval bonus when they appear in both the query
    # and a corpus chunk. Mix domain terms with standard application headings.
    "retrieval_phrases": [
        "executive summary",
        "organizational background",
        "statement of need",
        "program design",
        "impact data",
        "evaluation plan",
        "budget",
        "sustainability plan",
    ],
}


# ---------------------------------------------------------------------------
# LLM providers
# ---------------------------------------------------------------------------
# Single source of truth for the sidebar picker, llm.py's dispatch, and the
# provider tests. Each entry maps the display name to the SDK module that must
# be importable for it to work and the default model shown in the interface.
# Keeping these together is what lets a test assert that every provider the
# interface offers is actually reachable, rather than failing at click time.

LLM_PROVIDERS: dict[str, dict[str, str]] = {
    "Ollama (Local)": {
        # Called through Ollama's NATIVE /api/chat, not its OpenAI-compatible
        # endpoint: the compatibility layer discards the options block, which
        # silently pins every request to a 4096-token context. See llm.py.
        "module": "requests",
        # qwen3:4b was the best measured local option on an 8GB card: it is the
        # only model tried that stayed 100% on GPU at a 16k context (5.1GB
        # loaded) and the only one that extracted real deadlines and award
        # amounts from live listing pages. llama3.2:3b fits but returns
        # navigation links as grants and never found a deadline; deepseek-r1:8b
        # spills to CPU at 7.8GB.
        "default_model": "qwen3:4b",
        "needs_api_key": "",
        "secret_name": "",  # nothing to supply; the model runs on the machine
    },
    "OpenAI": {
        "module": "openai",
        # Deprecated by OpenAI; shuts down 2027-01-14. Change before then.
        "default_model": "gpt-4o-mini",
        "needs_api_key": "yes",
        "secret_name": "OPENAI_API_KEY",
    },
    "Google Gemini": {
        "module": "google.genai",
        # gemini-2.0-flash was shut down in June 2026; this is its stable successor.
        "default_model": "gemini-3.6-flash",
        "needs_api_key": "yes",
        "secret_name": "GEMINI_API_KEY",
    },
    "Anthropic Claude": {
        "module": "anthropic",
        # claude-sonnet-4-5 was retired on 2026-11-30; this is its replacement.
        "default_model": "claude-sonnet-5-5",
        "needs_api_key": "yes",
        "secret_name": "ANTHROPIC_API_KEY",
    },
    # A hosted deployment cannot reach a local Ollama, so something has to serve
    # the model there. OpenRouter's default here is a free-tier model, which
    # keeps a public instance free to run: the operator supplies one key in the
    # host's secrets and visitors need no account of their own.
    "OpenRouter": {
        "module": "openai",
        "secret_name": "OPENROUTER_API_KEY",
        # Free tier, 1M-token context. Chosen by running four free models through
        # the real extraction pipeline on the same four live sources: it matched
        # the others on grants, deadlines and amounts found and was 3-7x faster
        # (53s vs 153-388s), about 9x faster than local qwen3:4b. The free
        # Inkling 2 Small was the first choice but OpenRouter only serves it to
        # approved agent apps ("Gate Free Endpoints by Agentic Harness", 403).
        "default_model": "particle-ai/particle-1:free",
        "needs_api_key": "yes",
    },
}


# Offered as the default selection in the country filter. The full country list
# lives in app.py; this is just the subset relevant to your programs.
FOCUS_COUNTRIES: list[str] = [
    "Global / International",
    "United States",
]


# ---------------------------------------------------------------------------
# Grant sources
# ---------------------------------------------------------------------------
# Single source of truth for both the sidebar listing and the search itself.
#
#   searchable        fetched and read by the extraction agent. False means the
#                     entry is shown in the UI for reference but never fetched.
#   url_template      {q} is replaced with the URL-encoded funding goal.
#   query_responsive  True  = results genuinely change with {q}.
#                     False = a standing listing of current opportunities that
#                             returns the same page whatever you search for. Still
#                             worth scanning each run, but the funding goal does
#                             not filter it, so expect repeat hits across runs.
#                             Deduplication absorbs those.
#
# Every entry below was verified live: HTTP 200, enough anchors and visible text
# for the agent's structured path, and query responsiveness measured by fetching
# two unrelated queries and comparing the resulting link sets.
#
# Re-check these periodically. Sources go dark without notice, and several
# well-known ones already have: GlobalGiving and UN Women now return 403 to
# automated requests, the Ford Foundation grants database 404s, and DuckDuckGo's
# HTML endpoint serves a bot-challenge page to every query. All were removed
# rather than left in place returning nothing.

GRANT_SOURCES = [
    # -- Query-responsive: results genuinely change with the funding goal ----
    {
        "name": "Simpler.Grants.gov",
        "base_url": "https://simpler.grants.gov/search",
        "url_template": "https://simpler.grants.gov/search?status=forecasted&status=posted&query={q}",
        "searchable": True,
        "query_responsive": True,
        "note": "US federal opportunities",
    },
    {
        "name": "Web Search",
        "base_url": "https://www.bing.com/",
        "url_template": "https://www.bing.com/search?q={q}+{a}+grant",
        "searchable": True,
        "query_responsive": True,
        "note": "general web search, scoped to your applicant type; engines block scrapers without warning, so re-check this one first if yields drop",
    },
    {
        "name": "Terra Viva Grants",
        "base_url": "https://www.terravivagrants.org/",
        "url_template": "https://www.terravivagrants.org/?s={q}",
        "searchable": True,
        "query_responsive": True,
        "note": "international development and NGO funding",
    },
    {
        "name": "Proposals for NGOs",
        "base_url": "https://proposalsforngos.com/",
        "url_template": "https://proposalsforngos.com/?s={q}",
        "searchable": True,
        "query_responsive": True,
    },
    {
        "name": "Skoll Foundation",
        "base_url": "https://skoll.org/",
        "url_template": "https://skoll.org/?s={q}",
        "searchable": True,
        "query_responsive": True,
        "note": "social entrepreneurship; narrow scope, often returns nothing",
    },

    # -- Standing listings: scanned every run, but {q} does not filter them --
    {
        "name": "Philanthropy News Digest RFPs",
        "base_url": "https://philanthropynewsdigest.org/rfps",
        "url_template": "https://philanthropynewsdigest.org/rfps",
        "searchable": True,
        "query_responsive": False,
        "note": "current RFP listing (Candid)",
    },
    {
        "name": "The Grant Portal",
        "base_url": "https://www.thegrantportal.com/grants-for-nonprofits",
        "url_template": "https://www.thegrantportal.com/grants-for-nonprofits",
        "searchable": True,
        "query_responsive": False,
    },
    {
        "name": "GrantWatch",
        "base_url": "https://www.grantwatch.com/",
        "url_template": "https://www.grantwatch.com/",
        "searchable": True,
        "query_responsive": False,
        "note": "featured grants; their search endpoint now 404s",
    },
    {
        "name": "Instrumentl",
        "base_url": "https://www.instrumentl.com/grants",
        "url_template": "https://www.instrumentl.com/grants",
        "searchable": True,
        "query_responsive": False,
        "note": "public listing; full search needs an account",
    },
    {
        "name": "Kresge Foundation",
        "base_url": "https://kresge.org/grants-social-investments/current-funding-opportunities/",
        "url_template": "https://kresge.org/grants-social-investments/current-funding-opportunities/",
        "searchable": True,
        "query_responsive": False,
        "note": "current funding opportunities",
    },
    {
        "name": "Gates Foundation",
        "base_url": "https://www.gatesfoundation.org/about/how-we-work/grant-opportunities",
        "url_template": "https://www.gatesfoundation.org/about/how-we-work/grant-opportunities",
        "searchable": True,
        "query_responsive": False,
        "note": "open grant opportunities page",
    },

    # -- Reference only: never fetched -------------------------------------
    {
        "name": "LinkedIn",
        "base_url": "https://www.linkedin.com",
        "url_template": "",
        "searchable": False,
        "note": "import posts via the sidebar tool",
    },
]
