from __future__ import annotations

import calendar
import json
import re
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Iterable
from urllib.parse import quote_plus, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from grant_workspace.config import (
    DROP_EXPIRED_LIVE_GRANTS,
    DROP_EXPIRED_STORED_GRANTS,
    GRANT_SOURCES,
    LLM_PROVIDERS,
    MAX_RESULTS,
    MAX_STORE_CANDIDATES,
    MAX_STORED_GRANT_AGE_DAYS,
    MINIMUM_PASSING_SCORE,
    ORG_PROFILE,
    SCORING_WEIGHTS,
)
from grant_workspace.llm import call_llm
from grant_workspace.models import GrantOpportunity, SourceSearchRecord


# Country-filter selections that mean "do not constrain by location".
_WILDCARD_LOCATIONS = frozenset({"global / international", "global", "international"})

# Adverb forms are how funders usually phrase reach ("operating internationally"),
# so a bare \binternational\b missed the common case.
_GLOBAL_LANGUAGE = re.compile(r"\b(?:global|international|worldwide)(?:ly)?\b", re.I)

TOKEN_PATTERN = re.compile(r"[a-z0-9]+")
MONEY_PATTERN = re.compile(r"\$[\d,]+(?:\.\d{2})?(?:\s?(?:million|M|thousand|K))?", re.I)
DATE_PATTERN = re.compile(
    r"\b(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|"
    r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s*\d{4}|"
    r"\d{4}-\d{2}-\d{2})\b",
    re.I,
)


def tokenize(text: str) -> set[str]:
    return set(TOKEN_PATTERN.findall(text.lower()))


def compact(text: str) -> str:
    return " ".join(text.split())


def parse_money_value(text: str) -> float:
    digits = re.sub(r"[^0-9.]", "", text.replace(",", ""))
    if not digits:
        return 0.0
    try:
        return float(digits)
    except ValueError:
        return 0.0


def _safe_text(node) -> str:
    if not node:
        return ""
    return compact(node.get_text(" ", strip=True))


def build_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
            )
        }
    )
    return session


# ---------------------------------------------------------------------------
# Default sources — funding-goal-aware URL templates with {q} placeholder
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class SourceTarget:
    name: str
    url_template: str  # {q} = funding goal, {a} = applicant type

    def render(self, funding_goal: str, applicant_type: str = "") -> str:
        url = self.url_template
        if "{q}" in url:
            url = url.replace("{q}", quote_plus(funding_goal))
        if "{a}" in url:
            # Lets a general web search be scoped to the applicant type without
            # hardcoding one, e.g. "small business grant" vs "nonprofit grant".
            url = url.replace("{a}", quote_plus(applicant_type))
        return url


# Built from config.GRANT_SOURCES so the sidebar listing and the search itself
# can never drift apart. Reference-only entries are skipped.
DEFAULT_SOURCES: list[SourceTarget] = [
    SourceTarget(source["name"], source["url_template"])
    for source in GRANT_SOURCES
    if source.get("searchable", True) and source.get("url_template")
]


def parse_custom_sources(raw: str) -> list[SourceTarget]:
    """Parse user-supplied sources from the sidebar.

    Accepts one entry per line in either form:
        https://example.org/grants
        My Funder | https://example.org/grants?q={q}

    Lines starting with # are ignored.
    """
    targets: list[SourceTarget] = []
    if not raw:
        return targets
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "|" in line:
            name, _, url = line.partition("|")
            name = name.strip()
            url = url.strip()
        else:
            url = line
            host = urlparse(url).netloc or url
            name = host.replace("www.", "").split(".")[0].title() or url
        if not url.lower().startswith(("http://", "https://")):
            continue
        targets.append(SourceTarget(name=name, url_template=url))
    return targets


# ---------------------------------------------------------------------------
# Deterministic HTML cleaning — feed only what the LLM needs
# ---------------------------------------------------------------------------

_LINK_CONTEXT_CHARS = 320


def _link_context(anchor, link_text: str, max_chars: int = _LINK_CONTEXT_CHARS) -> str:
    """Text of the listing row a link sits in: the largest enclosing element that
    still reads as one entry rather than the whole list.

    Without this the model received titles and dates as two unrelated lists, and
    since it is told never to attribute a date it cannot tie to a grant, it
    correctly attributed none. On Simpler.Grants.gov the row reads "Close date Nov
    18, 2026 Status Open Title ... Award min $5,000", which ties every field to
    its title.
    """
    own_href = anchor.get("href", "").strip()
    best = ""
    node = anchor
    for _ in range(7):
        node = node.parent
        if node is None:
            break
        # A row ends where the next entry begins: once this element holds a
        # second, different link, it is the list rather than one item in it.
        # A length cap alone is not enough, since a short list fits under it.
        others = {
            a.get("href", "").strip()
            for a in node.find_all("a", href=True)
            if len(compact(a.get_text(" ", strip=True))) >= 4
        } - {own_href}
        if others:
            break
        text = compact(node.get_text(" ", strip=True))
        if len(text) > max_chars:
            break
        if len(text) > len(link_text) + 15:
            best = text
    return best


def _clean_listing_html(html: str, base_url: str, max_links: int = 60, max_chars: int = 5000) -> dict:
    """Strip a listing/search-results page down to anchors + visible text.

    Returns a dict with:
        - links: [{href, text, context}] absolute URLs, filtered to plausible
          grant pages; context is the text of the link's own listing row
        - text:  short cleaned visible-text excerpt
        - money_hints: list of $ amounts found
        - date_hints: list of date strings found
    """
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "header", "footer", "nav", "form", "dialog"]):
        tag.decompose()
    # Sign-in modals and cookie or ".gov" banners render as ordinary divs. On
    # Simpler.Grants.gov they filled 4,465 of the 5,000-character excerpt, and the
    # results began exactly where the excerpt was cut.
    for el in soup.select('[role="dialog"], [aria-modal="true"], [role="banner"], .usa-banner, .usa-modal'):
        el.decompose()

    base_host = urlparse(base_url).netloc
    seen: set[str] = set()
    links: list[dict] = []
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        text = compact(anchor.get_text(" ", strip=True))
        if not text or len(text) < 4 or len(text) > 220:
            continue
        absolute = urljoin(base_url, href)
        if absolute in seen:
            continue
        # Skip anchor-only, mailto, javascript, etc.
        scheme = urlparse(absolute).scheme
        if scheme not in ("http", "https"):
            continue
        # Skip obvious nav/utility links
        lowered = text.lower()
        if lowered in {"home", "login", "sign in", "sign up", "next", "previous", "menu", "search"}:
            continue
        seen.add(absolute)
        entry = {"href": absolute, "text": text[:220], "host": urlparse(absolute).netloc}
        context = _link_context(anchor, text)
        if context:
            entry["context"] = context
        links.append(entry)
        if len(links) >= max_links:
            break

    full_text = compact(soup.get_text(" ", strip=True))
    text_blob = full_text[:max_chars]
    # Scan the WHOLE page for hints, not just the excerpt the model is shown.
    # A listing page leads with boilerplate, so on a large page the first
    # max_chars is mostly chrome and the deadlines sit past the cut. Deriving
    # hints from the truncated blob meant date_hints came back empty on exactly
    # the pages that did carry dates, and the model was then told the page had
    # no dates on it.
    #
    # Note this is deliberately NOT solved by enlarging max_chars. Raising the
    # excerpt to 15k was measured: it pushed the three richest sources
    # (GrantWatch, Instrumentl, The Grant Portal) past the payload size where a
    # 3B local model still emits valid JSON, and all three dropped from working
    # extraction to zero grants. Hints are a dozen short strings, so they widen
    # what the model can see without growing the prompt materially.
    money_hints = list(dict.fromkeys(MONEY_PATTERN.findall(full_text)))[:12]
    date_hints = list(dict.fromkeys(DATE_PATTERN.findall(full_text)))[:12]

    return {
        "links": links,
        "text": text_blob,
        "money_hints": money_hints,
        "date_hints": date_hints,
        "base_host": base_host,
    }


def _lightly_clean_html(html: str, base_url: str, max_chars: int = 14000) -> str:
    """Looser cleaner for the manual-mode fallback.

    Drops only the obviously-useless tags (script/style/svg) and keeps the
    structural HTML so the agent can see headings, list items, attributes,
    and inline text the strict cleaner would have lost. Rewrites href/src to
    absolute URLs so the agent can quote real links back at us.
    """
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "iframe"]):
        tag.decompose()
    for anchor in soup.find_all("a", href=True):
        anchor["href"] = urljoin(base_url, anchor["href"].strip())
    rendered = str(soup)
    # Collapse runs of whitespace to keep token usage sane without losing structure.
    rendered = re.sub(r"\s+", " ", rendered)
    return rendered[:max_chars]


# ---------------------------------------------------------------------------
# LLM JSON helpers — strict, deterministic extraction
# ---------------------------------------------------------------------------

_THINK_BLOCK = re.compile(r"<think(?:ing)?\b[^>]*>.*?</think(?:ing)?>", re.S | re.I)
_THROUGH_THINK_CLOSE = re.compile(r"^.*?</think(?:ing)?>", re.S | re.I)


def _force_json(raw: str) -> object | None:
    """Best-effort JSON extraction from a possibly-noisy LLM response."""
    if not raw:
        return None
    raw = raw.strip()

    # Reasoning models (deepseek-r1 and similar) emit a <think> block before the
    # answer. Those blocks routinely contain braces, so the bracket scan below
    # would start inside the reasoning and never parse. Model agnosticism is a
    # stated feature of this app, so strip the block rather than excluding the
    # whole class of model.
    if "</think" in raw.lower():
        raw = _THINK_BLOCK.sub("", raw)
        if "</think" in raw.lower():
            # Truncated or malformed: keep everything after the last close tag.
            raw = _THROUGH_THINK_CLOSE.sub("", raw)
        raw = raw.strip()

    # Strip markdown fences
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z]*\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    # Try direct parse
    try:
        return json.loads(raw)
    except Exception:
        pass
    # Scan for an embedded JSON block. Objects are tried before arrays because
    # every caller expects the {"grants": [...]} envelope; starting at the first
    # "[" would return the inner array and fail the caller's dict check. Several
    # candidate starts are tried, since prose before the JSON often contains a
    # stray brace.
    for opener, closer in (("{", "}"), ("[", "]")):
        end = raw.rfind(closer)
        if end == -1:
            continue
        starts = [i for i, ch in enumerate(raw) if ch == opener and i < end]
        for start in starts[:6]:
            try:
                return json.loads(raw[start : end + 1])
            except Exception:
                continue
    return None


_AGENT_SYSTEM = (
    "You are an expert grant-research analyst helping "
    f"{ORG_PROFILE['organization_name']}, a {ORG_PROFILE['applicant_type']} whose "
    f"aim is to {ORG_PROFILE['mission'].rstrip('.').lower()}, discover relevant "
    "grant opportunities. You read raw web search/listing pages and decide which "
    "links are real grant opportunities versus navigation/marketing/blog content. "
    "You always respond with strict JSON matching the schema requested. No prose, "
    "no markdown fences, no commentary. Use null for unknown string fields."
)


# ---------------------------------------------------------------------------
# Deterministic sanity checks on what the model returns.
#
# The prompt already asks the model to skip navigation and marketing, and it
# still returns section headings, the source site's own subscription pricing,
# and the search query restated as an opportunity. Prompt rules are advisory;
# these are not. Keeping the checks here also keeps the design honest: the model
# performs perception, fixed code decides what survives.
# ---------------------------------------------------------------------------

# Award amounts are one-off sums. A recurring price is the source site's own
# paywall ("$100/month"), and a nine-figure total describes a whole database
# rather than a single grant. Both were returned by live runs.
_SUBSCRIPTION_PRICE = re.compile(r"/\s*(?:mo|month|yr|year)\b|per\s+(?:month|year|user|seat)", re.I)
_IMPLAUSIBLE_AWARD = 500_000_000.0

# Section headings and utility pages that repeatedly came back as opportunities.
_NAV_TITLES = frozenset({
    "how to apply", "apply", "apply now", "grants", "our grants", "grant opportunities",
    "grants & social investments", "grants and social investments", "social investments",
    "current funding opportunities", "funding opportunities", "for current grantees",
    "current grantees", "tax status definitions", "eligibility", "faq", "faqs",
    "about us", "contact us", "search", "resources", "news", "blog",
    "arts & culture", "american cities", "support our operations", "donate",
})


def _is_query_echo(title: str, funding_goal: str) -> bool:
    """True when the 'grant' is really the search query handed back.

    Seen on sources that render results via JavaScript: the cleaner delivers a
    shell page, the model has nothing to extract, and it returns the goal it was
    given as though it were an opportunity title.
    """
    title_tokens, goal_tokens = tokenize(title), tokenize(funding_goal)
    if not title_tokens or not goal_tokens:
        return False
    return len(title_tokens & goal_tokens) / len(title_tokens) >= 0.8


def _rejected_as_non_grant(title: str, funding_goal: str) -> str:
    """Reason this row is not an opportunity, or '' to keep it."""
    lowered = compact(title).lower().strip().rstrip(":")
    if lowered in _NAV_TITLES:
        return "navigation or section heading"
    if _is_query_echo(title, funding_goal):
        return "restates the search query"
    return ""


def _sanitized_funding(value: str) -> str:
    """Blank out amounts that cannot be award sizes, keeping the grant itself.

    A bad amount is not a reason to drop a real opportunity, so this degrades to
    'Unknown' rather than rejecting the row.
    """
    if not value or value == "Unknown":
        return value
    if _SUBSCRIPTION_PRICE.search(value):
        return "Unknown"
    # Score each amount on its own. parse_money_value strips non-digits from the
    # whole string, so a range like "$5,000 - $75,000" would otherwise collapse
    # to 500075000 and trip the guard that is meant to catch database totals.
    amounts = [parse_money_value(m) for m in MONEY_PATTERN.findall(value)]
    if not amounts:
        amounts = [parse_money_value(value)]
    if max(amounts) >= _IMPLAUSIBLE_AWARD:
        return "Unknown"
    return value


def _agent_call(llm_config: dict, system_prompt: str, user_prompt: str) -> str:
    """Wrap call_llm and pin the agent to temperature=0 for deterministic extraction.

    The search agent is an extractor, not a writer — we want the same input to
    produce the same JSON every time. We override whatever temperature the user
    set globally without mutating their config dict.
    """
    # Thinking is deliberately left at the model's default rather than switched
    # off. Measured on qwen3:4b via Ollama 0.30.8: with the default, the
    # scratchpad goes to its own "thinking" field and content comes back as 86
    # characters of clean JSON. With think=False the model reasons anyway, but
    # unseparated, so content came back as 11,880 characters of prose with the
    # JSON buried inside it, using more tokens and taking longer. Separated
    # reasoning is the better contract for an extractor.
    deterministic_config = {**llm_config, "temperature": 0.0}
    return call_llm(system_prompt, user_prompt, deterministic_config) or ""


def _agent_extract_grants_from_listing(
    source_name: str,
    source_url: str,
    funding_goal: str,
    countries: list[str],
    cleaned: dict,
    llm_config: dict,
) -> tuple[list[GrantOpportunity], str]:
    """Single-LLM-call extraction of up to 6 grants from a listing/search page.

    Returns (grants, error_note). The note is empty on a clean run and carries a
    short reason when the model was unreachable or returned nothing parseable,
    so the search audit can tell "this page had no grants" apart from "the
    extraction step never ran".
    """
    if not cleaned["links"] and len(cleaned["text"]) < 400:
        return [], ""

    payload = {
        "source_name": source_name,
        "source_url": source_url,
        "funding_goal": funding_goal,
        "focus_countries": countries or [],
        "mission_keywords": ORG_PROFILE["keywords"][:12],
        "page_text_excerpt": cleaned["text"],
        "candidate_links": cleaned["links"][:40],
        "money_strings_seen_on_page": cleaned["money_hints"],
        "date_strings_seen_on_page": cleaned["date_hints"],
    }

    user_prompt = (
        "Identify up to 6 distinct GRANT OPPORTUNITIES from the data below.\n"
        "Rules:\n"
        " 1. Only include items that look like real, actionable grant opportunities a "
        "an applicant of this type could apply for. Skip blog posts, news, login pages, category pages, "
        "and items that are clearly marketing.\n"
        " 2. Prefer the most specific link available for each opportunity. Use the exact "
        "absolute URL from candidate_links.\n"
        " 3. For fields where the page does not state a value, set the field to null. "
        "Do NOT invent funding amounts, deadlines, or eligibility text.\n"
        " 3b. Each candidate link may carry a 'context' field: the text of that link's own "
        "row in the listing. Values in a link's context belong to that grant, so use them. "
        "The deadline is the CLOSE date, due date, or application deadline, never a "
        "'posted date' or 'last updated' date. 'TBD' or '--' means unknown: use null. "
        "An award range such as 'Award min $5,000 Award max $50,000' is the funding_amount.\n"
        " 4. If the page text mentions a money amount or deadline near a specific grant "
        "title, you may attribute it to that grant. date_strings_seen_on_page lists every "
        "date found anywhere on the page, including past the excerpt; use one only when "
        "the excerpt ties it to that specific grant.\n"
        " 4b. funding_amount is the award an applicant could receive. It is NOT the "
        "source website's own subscription price (anything per month or per year), and "
        "NOT a total of all grants in a database. If the only figures on the page are "
        "those, set funding_amount to null.\n"
        " 4c. Never return the funding_goal text as a grant title. If the page yields no "
        "real opportunities, return an empty list.\n"
        " 5. Where parsing is ambiguous (e.g. truncated titles, vague summaries), use "
        "your best judgment to produce a clean human-readable title and a 1-3 sentence "
        "summary in your own words grounded in the page text.\n"
        " 6. Output STRICT JSON, no markdown, no commentary.\n\n"
        "Schema:\n"
        '{ "grants": [ { "title": str, "url": str, "summary": str|null, '
        '"deadline": str|null, "funding_amount": str|null, "eligibility": str|null, '
        '"location": str|null, "status": str|null, "confidence": float } ] }\n\n'
        "INPUT:\n" + json.dumps(payload, ensure_ascii=False)
    )

    raw = _agent_call(llm_config, _AGENT_SYSTEM, user_prompt)
    if raw.startswith("Error:"):
        return [], compact(raw)[:200]
    parsed = _force_json(raw)
    if not isinstance(parsed, dict):
        return [], "model returned no parseable JSON"
    grants_raw = parsed.get("grants") or []
    if not isinstance(grants_raw, list):
        return [], "model returned no parseable JSON"

    row_context = {link["href"]: link.get("context", "") for link in cleaned["links"]}
    out: list[GrantOpportunity] = []
    for item in grants_raw:
        if not isinstance(item, dict):
            continue
        title = (item.get("title") or "").strip()
        url = (item.get("url") or "").strip()
        if not title or len(title) < 5 or not url.startswith(("http://", "https://")):
            continue
        try:
            confidence = float(item.get("confidence") or 0.0)
        except Exception:
            confidence = 0.0
        if confidence < 0.35:
            continue
        if _rejected_as_non_grant(title, funding_goal):
            continue

        def _val(key: str, default: str) -> str:
            v = item.get(key)
            if v is None or (isinstance(v, str) and not v.strip()):
                return default
            return compact(str(v))[:600]

        out.append(
            GrantOpportunity(
                title=compact(title)[:250],
                source_name=source_name,
                source_url=url,
                search_url=source_url,
                summary=_val("summary", "Identified by AI agent from source listing.")[:900],
                deadline=_val("deadline", "Unknown"),
                funding_amount=_sanitized_funding(_val("funding_amount", "Unknown")),
                eligibility=_val("eligibility", "Unknown"),
                location=_val("location", "Unspecified"),
                status=_val("status", "Listed"),
                # The grant's own listing row plus what the model extracted, NOT
                # the page excerpt. raw_text feeds the fit score, and the excerpt
                # is identical for every grant on the page, so storing it gave
                # every grant the same goal-alignment evidence: 19 of 20 sampled
                # grants scored exactly 10/10 on the highest-weighted factor.
                raw_text=(
                    row_context.get(url, "") + "\n\n" + json.dumps(item, ensure_ascii=False)
                ).strip()[:4000],
            )
        )
    return out, ""


# ---------------------------------------------------------------------------
# Manual-mode fallback — used when the structured cleaner gives the agent
# thin signal, or when the structured extraction returns zero grants. The
# agent gets the lightly-cleaned raw HTML and is told to figure it out.
# ---------------------------------------------------------------------------

def _agent_extract_grants_manual(
    source_name: str,
    source_url: str,
    funding_goal: str,
    countries: list[str],
    raw_html: str,
    llm_config: dict,
) -> tuple[list[GrantOpportunity], str]:
    """Last-resort extraction when deterministic parsing fails.

    The agent receives the lightly-cleaned raw HTML and is explicitly told to
    use its judgment to recover grants from messy markup, JS-rendered shells,
    odd layouts, search-result blurbs, etc. Still constrained to strict JSON
    and to NOT invent funding amounts/deadlines.

    Returns (grants, error_note), same contract as the structured pass.
    """
    if not raw_html or len(raw_html) < 200:
        return [], ""

    payload = {
        "source_name": source_name,
        "source_url": source_url,
        "funding_goal": funding_goal,
        "focus_countries": countries or [],
        "mission_keywords": ORG_PROFILE["keywords"][:12],
        "raw_html_excerpt": raw_html,
    }

    user_prompt = (
        "MANUAL MODE: The deterministic parser could not cleanly identify grants on "
        "this page. Read the raw HTML below and use your own judgment to recover up "
        "to 6 GRANT OPPORTUNITIES. The page may be a search-results shell, an odd "
        "JS-rendered layout, a blog roundup, or otherwise messy.\n\n"
        "Rules:\n"
        " 1. Look for any structure that signals a grant: anchor text near money "
        "amounts, list items with deadlines, headings followed by funder names, "
        "search-result blurbs, etc.\n"
        " 2. For each grant, quote the most specific absolute URL you can find in "
        "the HTML (href attributes are already absolute). If no grant-specific URL "
        "exists, use the source_url.\n"
        " 3. Reconstruct a clean human-readable title even if the original markup "
        "split it across tags or truncated it.\n"
        " 4. Write a 1-3 sentence summary in your own words, grounded in what the "
        "HTML actually says. If the HTML is too thin to ground a summary, set it "
        "to null rather than inventing.\n"
        " 5. NEVER invent funding amounts, deadlines, or eligibility text — null "
        "them if not present.\n"
        " 6. Skip nav/login/blog/marketing items. If nothing on the page is a real "
        "grant opportunity, return {\"grants\": []}.\n"
        " 7. Output STRICT JSON, no markdown, no commentary.\n\n"
        "Schema:\n"
        '{ "grants": [ { "title": str, "url": str, "summary": str|null, '
        '"deadline": str|null, "funding_amount": str|null, "eligibility": str|null, '
        '"location": str|null, "status": str|null, "confidence": float, '
        '"reasoning": str } ] }\n\n'
        "INPUT:\n" + json.dumps(payload, ensure_ascii=False)
    )

    raw = _agent_call(llm_config, _AGENT_SYSTEM, user_prompt)
    if raw.startswith("Error:"):
        return [], compact(raw)[:200]
    parsed = _force_json(raw)
    if not isinstance(parsed, dict):
        return [], "model returned no parseable JSON"
    grants_raw = parsed.get("grants") or []
    if not isinstance(grants_raw, list):
        return [], "model returned no parseable JSON"

    out: list[GrantOpportunity] = []
    for item in grants_raw:
        if not isinstance(item, dict):
            continue
        title = (item.get("title") or "").strip()
        url = (item.get("url") or "").strip() or source_url
        if not title or len(title) < 5 or not url.startswith(("http://", "https://")):
            continue
        try:
            confidence = float(item.get("confidence") or 0.0)
        except Exception:
            confidence = 0.0
        # Manual mode threshold is slightly higher since signal is noisier.
        if confidence < 0.45:
            continue
        if _rejected_as_non_grant(title, funding_goal):
            continue

        def _val(key: str, default: str) -> str:
            v = item.get(key)
            if v is None or (isinstance(v, str) and not v.strip()):
                return default
            return compact(str(v))[:600]

        out.append(
            GrantOpportunity(
                title=compact(title)[:250],
                source_name=source_name,
                source_url=url,
                search_url=source_url,
                summary=_val("summary", "Recovered by AI agent in manual mode from messy markup.")[:900],
                deadline=_val("deadline", "Unknown"),
                funding_amount=_sanitized_funding(_val("funding_amount", "Unknown")),
                eligibility=_val("eligibility", "Unknown"),
                location=_val("location", "Unspecified"),
                status=_val("status", "Listed"),
                raw_text=("[manual mode]\n" + json.dumps(item, ensure_ascii=False))[:4000],
            )
        )
    return out, ""


# ---------------------------------------------------------------------------
# Per-source agentic search
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class SearchContext:
    session: requests.Session
    funding_goal: str
    countries: list[str]
    llm_config: dict


_QUERY_STOPWORDS = frozenset(
    "a an the and or of for in on to with by at from into across about as is are be "
    "our their its this that these those who which".split()
)
# Words that describe almost any grant and so narrow nothing in a search engine.
_QUERY_FILLER = frozenset(
    "program programs project projects initiative initiatives service services support "
    "access area areas underserved based related focused local new grant grants funding "
    "fund funds organization organizations nonprofit nonprofits effort efforts activities "
    "opportunities opportunity".split()
)
_QUERY_TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def search_query_variants(funding_goal: str, max_variants: int = 3) -> list[str]:
    """Short keyword queries derived from a natural-language funding goal.

    Search boxes on grant portals generally require every word to match, so the
    goal typed as a sentence returns nothing. Measured on Simpler.Grants.gov:
    "after-school education programs for underserved youth" returned 0 results,
    "education youth" returned 46. No single pair of words wins every goal
    ("after-school education" found 4), so each adjacent pair of content words is
    queried and the pages are merged; ranking narrows the combined set, which is
    how the app is meant to work: broad search first, then rank.
    """
    terms: list[str] = []
    for tok in _QUERY_TOKEN.findall((funding_goal or "").lower()):
        if tok in _QUERY_STOPWORDS or tok in _QUERY_FILLER or tok in terms:
            continue
        terms.append(tok)
    if not terms:
        return [funding_goal]
    if len(terms) == 1:
        return terms
    return [f"{a} {b}" for a, b in zip(terms, terms[1:])][:max_variants]


def _merge_cleaned(pages: list[dict], max_links: int = 60) -> dict:
    """Combine several cleaned result pages into one payload for a single model
    call. Links interleave so every query contributes to what the model sees."""
    merged_links: list[dict] = []
    seen: set[str] = set()
    for i in range(max(len(p["links"]) for p in pages)):
        for page in pages:
            if i < len(page["links"]) and page["links"][i]["href"] not in seen:
                seen.add(page["links"][i]["href"])
                merged_links.append(page["links"][i])
    return {
        "links": merged_links[:max_links],
        "text": pages[0]["text"],
        "money_hints": list(dict.fromkeys(h for p in pages for h in p["money_hints"]))[:12],
        "date_hints": list(dict.fromkeys(h for p in pages for h in p["date_hints"]))[:12],
        "base_host": pages[0]["base_host"],
    }


def _search_one_source(target: SourceTarget, context: SearchContext) -> tuple[list[GrantOpportunity], SourceSearchRecord]:
    applicant = ORG_PROFILE["applicant_type"]
    if "{q}" in target.url_template:
        queries = search_query_variants(context.funding_goal)
    else:
        queries = [context.funding_goal]  # standing listing: the query is not used

    fetched: list[tuple[str, requests.Response]] = []
    last_error = ""
    for q in queries:
        page_url = target.render(q, applicant)
        try:
            resp = context.session.get(page_url, timeout=30)
            resp.raise_for_status()
            fetched.append((page_url, resp))
        except requests.RequestException as exc:
            last_error = exc.__class__.__name__

    if not fetched:
        return [], SourceSearchRecord(
            source_name=target.name,
            query=context.funding_goal,
            attempted=True,
            result_count=0,
            notes=f"Fetch failed: {last_error}.",
        )

    url, response = fetched[0]
    cleaned = _merge_cleaned([_clean_listing_html(r.text, base_url=u) for u, r in fetched])
    structured_signal = bool(cleaned["links"]) and len(cleaned["text"]) >= 400
    notes_parts: list[str] = []
    if len(queries) > 1:
        notes_parts.append("queried " + ", ".join(f"'{q}'" for q in queries))
    grants: list[GrantOpportunity] = []

    if structured_signal:
        try:
            grants, extract_error = _agent_extract_grants_from_listing(
                source_name=target.name,
                source_url=url,
                funding_goal=context.funding_goal,
                countries=context.countries,
                cleaned=cleaned,
                llm_config=context.llm_config,
            )
            if extract_error:
                notes_parts.append(f"structured pass failed: {extract_error}")
            else:
                notes_parts.append("structured pass" + (" (no grants)" if not grants else ""))
        except Exception as exc:
            notes_parts.append(f"structured pass error: {exc.__class__.__name__}")
    else:
        notes_parts.append("structured pass skipped (thin signal)")

    # Manual fallback when structured pass returned nothing OR signal was thin.
    if not grants and len(response.text) >= 200:
        try:
            raw_excerpt = _lightly_clean_html(response.text, base_url=url)
            grants, manual_error = _agent_extract_grants_manual(
                source_name=target.name,
                source_url=url,
                funding_goal=context.funding_goal,
                countries=context.countries,
                raw_html=raw_excerpt,
                llm_config=context.llm_config,
            )
            if manual_error:
                notes_parts.append(f"manual mode failed: {manual_error}")
            else:
                notes_parts.append("manual mode" + (" (no grants)" if not grants else ""))
        except Exception as exc:
            notes_parts.append(f"manual mode error: {exc.__class__.__name__}")

    if not grants and not notes_parts:
        notes_parts.append("Page returned no usable content (may require JS/login).")

    return grants, SourceSearchRecord(
        source_name=target.name,
        query=context.funding_goal,
        attempted=True,
        result_count=len(grants),
        notes=" → ".join(notes_parts),
    )


# ---------------------------------------------------------------------------
# Ranking — unchanged scoring rubric (used by tests, linkedin pipeline, cache)
# ---------------------------------------------------------------------------

def _content_terms(text: str) -> set[str]:
    """Words worth matching: no stopwords, no grant-generic filler, no fragments."""
    return {
        t for t in tokenize(text or "")
        if len(t) > 2 and t not in _QUERY_STOPWORDS and t not in _QUERY_FILLER
    }


def _matched_terms(terms: set[str], haystack_tokens: set[str]) -> set[str]:
    """Terms present in the text, allowing simple word-form variation.

    "education" should match "educational", and "clinic" should match
    "clinics". Without this, a grant titled "Educational Access Equity Grants"
    scored zero against an education goal. Prefix matching from five letters up
    covers plurals and adjectival forms without a stemming dependency.
    """
    matched = set()
    for term in terms:
        if term in haystack_tokens:
            matched.add(term)
        elif len(term) >= 5 and any(
            tok.startswith(term) or (len(tok) >= 5 and term.startswith(tok))
            for tok in haystack_tokens
        ):
            matched.add(term)
    return matched


def rank_opportunity(
    opportunity: GrantOpportunity,
    funding_goal: str,
    countries: list[str] | None = None,
) -> GrantOpportunity:
    haystack = " ".join(
        [
            opportunity.title,
            opportunity.summary,
            opportunity.eligibility,
            opportunity.location,
            opportunity.raw_text,
        ]
    ).lower()
    haystack_tokens = tokenize(haystack)

    # Only words that carry meaning are matched. Counting "for", "in" and
    # "programs" meant any grant text overlapped any goal: four incidental
    # matches already hit the 10-point cap.
    goal_terms = _content_terms(funding_goal)
    mission_terms = _content_terms(" ".join(ORG_PROFILE["funding_priorities"] + ORG_PROFILE["keywords"]))

    goal_matched = _matched_terms(goal_terms, haystack_tokens)
    mission_overlap = len(_matched_terms(mission_terms, haystack_tokens))

    # Share of the goal's key terms the grant mentions, on the 0-10 scale. Read
    # as "this grant mentions 3 of the 4 things you asked for", which a grants
    # lead can check, unlike a count against an arbitrary cap.
    goal_score = round(10.0 * len(goal_matched) / len(goal_terms), 2) if goal_terms else 5.0
    mission_score = min(10.0, mission_overlap * 0.9)
    # Applicant fit is driven by the profile's eligibility terms rather than
    # hardcoded nonprofit language, so the same rubric serves a university, a
    # small business, or an individual applicant. One match establishes
    # eligibility; further matches add corroborating signal.
    eligibility_hits = sum(
        1 for term in ORG_PROFILE["eligibility_terms"] if term.lower() in haystack
    )
    if eligibility_hits:
        applicant_fit_score = min(10.0, 8.0 + (eligibility_hits - 1) * 1.0)
    else:
        applicant_fit_score = 3.5

    deadline_score = 6.0 if opportunity.deadline != "Unknown" else 3.0
    if opportunity.deadline.lower() == "ongoing":
        deadline_score = 8.5
    if "closed" in opportunity.status.lower():
        deadline_score = 0.5

    funding_value = parse_money_value(opportunity.funding_amount)
    funding_score = 5.0
    if funding_value >= 50000:
        funding_score = 8.5
    elif funding_value >= 10000:
        funding_score = 7.0
    elif funding_value > 0:
        funding_score = 6.0

    evidence_score = 3.5
    for phrase in ORG_PROFILE["evidence_phrases"]:
        if phrase in haystack:
            evidence_score += 0.7
    evidence_score = min(10.0, evidence_score)

    # "Global / International" is the interface's no-filter option, and its help
    # text says so. Treating it as a keyword to match against was dropping every
    # grant that did not happen to contain the words "global" or "international",
    # including US-only grants, on the filter's default selection.
    #
    # So: the wildcard turns the geographic gate OFF. Specific countries turn it
    # ON, because excluding grants that name none of them is the entire point of
    # picking them. Choosing the wildcard alongside specific countries keeps the
    # gate off while still rewarding the specific matches, which is the only
    # reading under which both selections mean something.
    location_score = 5.0
    is_country_mismatch = False
    matched_countries: list[str] = []
    if countries:
        selected = [(c, c.lower()) for c in countries]
        unconstrained = any(low in _WILDCARD_LOCATIONS for _, low in selected)
        specific = [(name, low) for name, low in selected if low not in _WILDCARD_LOCATIONS]

        best = 0.0
        if unconstrained and _GLOBAL_LANGUAGE.search(haystack):
            best = max(best, 7.0)
        for name, low in specific:
            if low == "united states":
                hit = re.search(r"\b(united states|usa|u\.s\.|national)\b", haystack)
            else:
                hit = re.search(r"\b" + re.escape(low) + r"\b", haystack)
            if hit:
                best = max(best, 10.0)
                matched_countries.append(name)

        if best:
            location_score = best
        elif unconstrained:
            # No geographic signal found, but the user did not ask to filter.
            location_score = 5.0
        else:
            location_score = 0.0
            is_country_mismatch = True

    factor_scores = {
        "goal_alignment": goal_score,
        "mission_alignment": mission_score,
        "applicant_fit": applicant_fit_score,
        "deadline_quality": deadline_score,
        "funding_level": funding_score,
        "evidence_alignment": evidence_score,
        "location_alignment": location_score,
    }
    weighted_total = sum(factor_scores[k] * w for k, w in SCORING_WEIGHTS.items())

    if is_country_mismatch:
        weighted_total = 0.0

    total_score = round(min(10.0, weighted_total), 2)

    notes: list[str] = []
    if goal_score >= 7:
        notes.append("Strong topical overlap with the funding goal.")
    if applicant_fit_score >= 8:
        notes.append(
            f"Eligibility language looks promising for "
            f"{ORG_PROFILE['organization_name']}."
        )
    if deadline_score >= 8:
        notes.append("Deadline handling appears favorable or ongoing.")
    if evidence_score >= 7:
        notes.append(
            f"Opportunity language aligns with how {ORG_PROFILE['organization_name']} "
            "frames its work."
        )
    if matched_countries:
        # Name what actually matched, not everything that was selected, and say
        # it even when the wildcard is also on: a real country hit is worth
        # reporting either way.
        notes.append(f"Mentions {', '.join(matched_countries)}.")

    opportunity.scoring_breakdown = {
        "goal_alignment": round(goal_score, 2),
        "mission_alignment": round(mission_score, 2),
        "applicant_fit": round(applicant_fit_score, 2),
        "deadline_quality": round(deadline_score, 2),
        "funding_level": round(funding_score, 2),
        "evidence_alignment": round(evidence_score, 2),
        "location_alignment": round(location_score, 2),
    }
    opportunity.ranking_notes = notes
    opportunity.total_score = total_score
    return opportunity


# ---------------------------------------------------------------------------
# Staleness — deadline parsing and age-out for stored grants
# ---------------------------------------------------------------------------
#
# Deadlines arrive as free text ("October 31, 2026", "2026-10-31", "Ongoing",
# "Unknown (check post)"), so parsing is best effort. The bias throughout is
# conservative: an unparseable deadline is treated as unknown, never as expired.
# Dropping a grant that is still open is a worse error than showing one that
# has closed, because the user can see and dismiss the latter.

_ROLLING_MARKERS = (
    "ongoing", "rolling", "continuous", "anytime", "no deadline",
    "open until", "year-round", "year round",
)

_CLOSED_MARKERS = ("closed", "expired", "no longer", "ended")

# (format, has_day). Month-only formats resolve to the END of that month, so
# "October 2026" does not read as expired on 2 October.
_DEADLINE_FORMATS: tuple[tuple[str, bool], ...] = (
    ("%Y-%m-%d", True),
    ("%m/%d/%Y", True),
    ("%m/%d/%y", True),
    ("%B %d, %Y", True),
    ("%B %d %Y", True),
    ("%b %d, %Y", True),
    ("%b %d %Y", True),
    ("%d %B %Y", True),
    ("%d %b %Y", True),
    ("%B %Y", False),
    ("%b %Y", False),
)

_DATE_CANDIDATE = re.compile(
    r"\d{4}-\d{1,2}-\d{1,2}"
    r"|\d{1,2}/\d{1,2}/\d{2,4}"
    r"|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4}"
    r"|\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{4}"
    r"|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{4}",
    re.I,
)


def deadline_is_rolling(text: str) -> bool:
    """True when the deadline says the opportunity never closes on a fixed date."""
    return any(marker in (text or "").lower() for marker in _ROLLING_MARKERS)


def _end_of_month(value: date) -> date:
    days = calendar.monthrange(value.year, value.month)[1]
    return value.replace(day=days)


def parse_deadline_date(text: str) -> date | None:
    """Best-effort date from a free-text deadline. None when unparseable."""
    if not text:
        return None
    cleaned = compact(text).strip().rstrip(".,;")
    if not cleaned or "unknown" in cleaned.lower():
        return None

    attempts = [cleaned]
    attempts.extend(m.group(0) for m in _DATE_CANDIDATE.finditer(cleaned))

    for attempt in attempts:
        candidate = attempt.strip().rstrip(".,;").replace(".", "")
        for fmt, has_day in _DEADLINE_FORMATS:
            try:
                parsed = datetime.strptime(candidate, fmt).date()
            except ValueError:
                continue
            return parsed if has_day else _end_of_month(parsed)
    return None


def _parse_timestamp(text: str) -> date | None:
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.strip().replace("Z", "+00:00")).date()
    except ValueError:
        return None


_NUMERIC_DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b")


def deadline_has_passed(text: str, today: date | None = None) -> bool:
    """True only when the deadline has passed under every plausible reading.

    "06/10/2026" is 10 June in US order and 6 October in most other places, and
    sources here are international. When both day and month could be either,
    the deadline counts as passed only if both readings are in the past: hiding
    a grant that is still open is the worse error.
    """
    today = today or date.today()
    if not text or deadline_is_rolling(text):
        return False
    parsed = parse_deadline_date(text)
    if parsed is None or parsed >= today:
        return False
    m = _NUMERIC_DATE.search(text)
    if m:
        first, second, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if first <= 12 and second <= 12 and first != second:
            year = year + 2000 if year < 100 else year
            try:
                swapped = date(year, second, first)
            except ValueError:
                swapped = None
            if swapped is not None and swapped >= today:
                return False
    return True


def listing_expiry(opportunity: GrantOpportunity, today: date | None = None) -> str:
    """Why a grant found live should not be shown, or "" to keep it.

    The discovery audit found 3 of 5 extracted dated deadlines had already passed,
    one by seven years, because some sources keep old calls online. Until then
    only stored grants were expired, on the theory that a live listing is better
    evidence than a parsed date; but here the date came from the live listing.
    """
    status = (opportunity.status or "").lower()
    if any(marker in status for marker in _CLOSED_MARKERS):
        return "status says closed"
    if deadline_has_passed(opportunity.deadline, today):
        return "deadline passed"
    return ""


def stored_grant_staleness(
    opportunity: GrantOpportunity,
    today: date | None = None,
    max_age_days: int = 0,
) -> str:
    """Why this stored grant should be dropped from the merge, or "" to keep it.

    The returned string is a human-readable reason, surfaced in the search audit
    so a shrinking result count is explainable rather than mysterious.
    """
    today = today or date.today()

    status = (opportunity.status or "").lower()
    if any(marker in status for marker in _CLOSED_MARKERS):
        return "status says closed"

    if deadline_has_passed(opportunity.deadline, today):
        deadline = parse_deadline_date(opportunity.deadline)
        return f"deadline passed ({deadline.isoformat()})"

    if max_age_days > 0:
        discovered = _parse_timestamp(opportunity.created_at)
        if discovered is not None:
            age = (today - discovered).days
            if age > max_age_days:
                return f"discovered {age} days ago"

    return ""


# ---------------------------------------------------------------------------
# Main entry point — agentic search + cache integration
# ---------------------------------------------------------------------------

def search_and_rank_grants(
    funding_goal: str,
    countries: list[str] | None = None,
    llm_config: dict | None = None,
    custom_sources: list[SourceTarget] | str | None = None,
    skip_default_sources: bool = False,  # True when called for custom-only search
    include_stored: bool = True,
) -> tuple[list[GrantOpportunity], list[SourceSearchRecord]]:
    """Agentic grant discovery.

    1. Build a list of sources (default and/or user-supplied, depending on
       skip_default_sources).
    2. For each source: fetch the listing, deterministically clean it, ask the
       LLM to extract structured grant opportunities (strict JSON).
    3. Rank fresh results, then merge in previously discovered grants from the
       shared store so each run builds on what earlier runs found.
    4. Dedupe and write the fresh results back to the store.

    When include_stored is False the shared store is written to but never read,
    which is what the custom-source pass wants: app.py runs that pass separately
    and would otherwise merge the same stored grants in twice.

    When skip_default_sources=True only the sources supplied via custom_sources
    are searched — the DEFAULT_SOURCES list is not touched. This lets app.py
    run the original scraper (which calls this function without the flag) and
    then run a separate agentic pass over user-added URLs without duplicating
    work on the default sources.
    """
    from grant_workspace.vector_store import GrantVectorStore

    countries = countries or []
    llm_config = llm_config or {
        "provider": "Ollama (Local)",
        "model_name": LLM_PROVIDERS["Ollama (Local)"]["default_model"],
        "api_key": "",
        "base_url": "",
    }

    if isinstance(custom_sources, str):
        custom_sources = parse_custom_sources(custom_sources)
    custom_sources = custom_sources or []

    # -----------------------------------------------------------------------
    # Guard: respect skip_default_sources.
    # When False (the default) behaviour is identical to the original code.
    # When True only the caller-supplied custom_sources are searched, so the
    # default sources are never re-fetched during an agentic-only pass.
    # -----------------------------------------------------------------------
    if skip_default_sources:
        targets: list[SourceTarget] = list(custom_sources)
    else:
        targets: list[SourceTarget] = list(DEFAULT_SOURCES) + list(custom_sources)

    context = SearchContext(
        session=build_session(),
        funding_goal=funding_goal or f"{ORG_PROFILE['domain_label']} grant",
        countries=countries,
        llm_config=llm_config,
    )

    opportunities: OrderedDict[str, GrantOpportunity] = OrderedDict()
    source_records: list[SourceSearchRecord] = []

    try:
        store = GrantVectorStore()
    except Exception as exc:
        store = None
        source_records.append(
            SourceSearchRecord(
                source_name="Grant Store",
                query=funding_goal,
                attempted=False,
                result_count=0,
                notes=f"Cache unavailable for upsert: {exc}",
            )
        )

    fresh_results: list[GrantOpportunity] = []
    expired_live: dict[str, int] = {}
    for target in targets:
        results, record = _search_one_source(target, context)
        source_records.append(record)
        for opportunity in results:
            if DROP_EXPIRED_LIVE_GRANTS:
                reason = listing_expiry(opportunity)
                if reason:
                    # Not shown and not stored: an expired call is not a lead.
                    expired_live[target.name] = expired_live.get(target.name, 0) + 1
                    continue
            rank_opportunity(opportunity, funding_goal, countries)
            fresh_results.append(opportunity)
            current = opportunities.get(opportunity.dedupe_key())
            if current is None or opportunity.total_score > current.total_score:
                opportunities[opportunity.dedupe_key()] = opportunity

    if expired_live:
        total = sum(expired_live.values())
        detail = ", ".join(f"{n} from {src}" for src, n in sorted(expired_live.items()))
        source_records.append(
            SourceSearchRecord(
                source_name="Expired listings",
                query=funding_goal,
                attempted=True,
                result_count=0,
                notes=f"{total} grant(s) hidden because the deadline has passed or the "
                      f"listing says closed ({detail}).",
            )
        )

    # -----------------------------------------------------------------------
    # Merge in everything previous runs found.
    #
    # Stored grants are re-ranked from scratch against THIS run's funding goal
    # and country filter. Their persisted total_score was computed against
    # whatever goal was current when they were discovered, so reusing it would
    # rank them against the wrong question. Re-ranking also means the country
    # gate applies to stored grants exactly as it does to fresh ones.
    #
    # A live result always wins over a stored copy of the same grant: the fetch
    # that just happened has the current deadline and status, the stored row may
    # be months old. So stored entries only fill keys the fresh pass did not
    # produce.
    # -----------------------------------------------------------------------
    if include_stored and store is not None:
        try:
            # Push what SQL can express to the server so the row budget is spent
            # on usable rows. Deadline expiry cannot go server-side: deadline is
            # free text, so it is re-checked per candidate below.
            discovered_since = None
            if DROP_EXPIRED_STORED_GRANTS and MAX_STORED_GRANT_AGE_DAYS > 0:
                cutoff = datetime.now(timezone.utc) - timedelta(days=MAX_STORED_GRANT_AGE_DAYS)
                discovered_since = cutoff.isoformat()

            candidates = store.load_for_merge(
                limit=MAX_STORE_CANDIDATES,
                discovered_since=discovered_since,
                exclude_closed=DROP_EXPIRED_STORED_GRANTS,
            )
            merged = 0
            already_live = 0
            stale_reasons: dict[str, int] = {}
            for stored in candidates:
                key = stored.dedupe_key()
                if key in opportunities:
                    already_live += 1
                    continue
                if DROP_EXPIRED_STORED_GRANTS:
                    reason = stored_grant_staleness(
                        stored, max_age_days=MAX_STORED_GRANT_AGE_DAYS
                    )
                    if reason:
                        # Bucket by kind, not by exact date or day count, so the
                        # audit note stays short however many grants expired.
                        bucket = re.sub(r"\d+", "N", reason.split(" (")[0])
                        stale_reasons[bucket] = stale_reasons.get(bucket, 0) + 1
                        continue
                rank_opportunity(stored, funding_goal, countries)
                stored.from_store = True
                opportunities[key] = stored
                merged += 1

            note = (
                f"{len(candidates)} stored grant(s) re-ranked against this goal; "
                f"{merged} added as candidates, {already_live} already found live. "
                "The score threshold still applies to these."
            )
            if stale_reasons:
                detail = ", ".join(f"{count} {kind}" for kind, count in sorted(stale_reasons.items()))
                note += f" Dropped as stale: {detail}."

            source_records.append(
                SourceSearchRecord(
                    source_name="Grant Store",
                    query=funding_goal,
                    attempted=True,
                    result_count=merged,
                    notes=note,
                )
            )
        except Exception as exc:
            source_records.append(
                SourceSearchRecord(
                    source_name="Grant Store",
                    query=funding_goal,
                    attempted=True,
                    result_count=0,
                    notes=f"Could not read stored grants: {type(exc).__name__} - {exc}",
                )
            )

    if store is not None and fresh_results:
        try:
            store.upsert_many(fresh_results)
        except Exception as exc:
            source_records.append(
                SourceSearchRecord(
                    source_name="Cloud DB Cache",
                    query="Upsert Batch",
                    attempted=True,
                    result_count=0,
                    notes=f"Failed to write discovered grants to cache: {type(exc).__name__} - {exc}",
                )
            )

    ranked = sorted(opportunities.values(), key=lambda item: item.total_score, reverse=True)
    filtered = [item for item in ranked if item.total_score > MINIMUM_PASSING_SCORE]
    return filtered[:MAX_RESULTS], source_records
