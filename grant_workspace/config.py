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

# Also drop stored grants first recorded more than this many days ago, whatever
# their deadline says. This is the backstop for the common case of a grant whose
# deadline never parsed ("Unknown", "See post"), which deadline checking alone
# can never retire. Set to 0 to disable age-based dropping.
MAX_STORED_GRANT_AGE_DAYS = 365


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
        "module": "openai",  # served through Ollama's OpenAI-compatible endpoint
        "default_model": "llama3.2",
        "needs_api_key": "",
    },
    "OpenAI": {
        "module": "openai",
        "default_model": "gpt-4o-mini",
        "needs_api_key": "yes",
    },
    "Google Gemini": {
        "module": "google.genai",
        "default_model": "gemini-2.0-flash",
        "needs_api_key": "yes",
    },
    "Anthropic Claude": {
        "module": "anthropic",
        "default_model": "claude-sonnet-4-5",
        "needs_api_key": "yes",
    },
    "OpenRouter": {
        "module": "openai",
        "default_model": "openai/gpt-oss-120b:free",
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
