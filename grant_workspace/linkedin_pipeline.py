"""
grant_workspace/linkedin_pipeline.py
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Manual LinkedIn grant import pipeline (Option A — no API key needed).

Teams often receive grant announcements via LinkedIn posts.  This pipeline
lets a team member paste a LinkedIn post URL *or* the raw post text directly
into the app.  The pipeline then:

1. Tries to fetch the post HTML if a URL is given (public posts only).
2. Falls back to the raw pasted text if the page is behind a login wall.
3. Uses regex + heuristic extraction to pull out grant details.
4. Wraps the result in a GrantOpportunity and saves it to the shared store.
5. Returns the parsed opportunity so the UI can display a confirmation.
"""
from __future__ import annotations

import re
import logging
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

from grant_workspace.config import ORG_PROFILE
from grant_workspace.models import GrantOpportunity

log = logging.getLogger(__name__)

_SOURCE_NAME = "LinkedIn (Manual Import)"
_LINKEDIN_DOMAINS = {"linkedin.com", "www.linkedin.com", "lnkd.in"}

# ---------------------------------------------------------------------------
# Money / deadline / title heuristics
# ---------------------------------------------------------------------------

_MONEY_RE = re.compile(
    r"(?:USD\s?|US\$|\$)\s?[\d,]+(?:\.\d+)?(?:\s?(?:million|M|k|thousand))?",
    re.IGNORECASE,
)
_DEADLINE_RE = re.compile(
    r"(?:deadline|apply by|due|closes?|submission|due date)[:\s]+([A-Za-z0-9 ,/–-]{5,40})",
    re.IGNORECASE,
)
_AMOUNT_LABEL_RE = re.compile(
    r"(?:grant|award|funding|up to|worth|amount)[:\s]+([A-Za-z0-9$,. ]{3,40})",
    re.IGNORECASE,
)
_URL_RE = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)


def _extract_text_from_url(url: str, session: requests.Session | None = None) -> str:
    """
    Try to retrieve readable text from a LinkedIn post URL.
    LinkedIn aggressively blocks bots, so we often get a login wall.
    Returns empty string if the fetch fails or content is gated.
    """
    if session is None:
        session = requests.Session()
        session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0 Safari/537.36"
                )
            }
        )
    try:
        response = session.get(url, timeout=15)
        if response.status_code != 200:
            return ""
        soup = BeautifulSoup(response.text, "html.parser")
        # LinkedIn public post pages sometimes render content in these tags
        for tag in soup.find_all(["script", "style", "noscript"]):
            tag.decompose()
        return " ".join(soup.get_text(" ", strip=True).split())
    except Exception as exc:
        log.debug("LinkedIn URL fetch failed: %s", exc)
        return ""


def _is_linkedin_url(text: str) -> bool:
    text = text.strip()
    if not text.startswith("http"):
        return False
    try:
        parsed = urlparse(text)
        return parsed.netloc in _LINKEDIN_DOMAINS
    except Exception:
        return False


def _extract_source_url(raw_text: str, linkedin_url: str) -> str:
    """Return the first non-LinkedIn URL in the post, falling back to the post URL."""
    for match in _URL_RE.finditer(raw_text):
        url = match.group(0).rstrip(".,)")
        try:
            parsed = urlparse(url)
            if parsed.netloc not in _LINKEDIN_DOMAINS:
                return url
        except Exception:
            pass
    return linkedin_url or "https://www.linkedin.com"


def _extract_title(text: str) -> str:
    """
    Heuristic: the first line that looks like a headline (not a hashtag line,
    not a bare URL, reasonably short).
    """
    for line in text.split("\n"):
        line = line.strip()
        if len(line) < 10 or len(line) > 200:
            continue
        if line.startswith("http") or line.startswith("#"):
            continue
        if line.lower().startswith(("apply", "share", "like", "comment", "follow")):
            continue
        return line
    # Fall back: first 120 chars
    return text[:120].replace("\n", " ").strip()


def _extract_deadline(text: str) -> str:
    match = _DEADLINE_RE.search(text)
    if match:
        return match.group(1).strip().rstrip(".,;")
    return "Unknown (check post)"


def _extract_funding(text: str) -> str:
    # Try labelled amount first
    label_match = _AMOUNT_LABEL_RE.search(text)
    if label_match:
        amount = label_match.group(1).strip()
        if any(c.isdigit() for c in amount):
            return amount
    # Try raw dollar figures
    money_matches = _MONEY_RE.findall(text)
    if money_matches:
        return money_matches[0]
    return "See post"


def _extract_eligibility(text: str) -> str:
    patterns = [
        r"eligible\s+(?:applicants?|organizations?|nonprofits?)[:\s]+([^.]{10,120})",
        r"open\s+to\s+([^.]{10,120})",
        r"who\s+can\s+apply[:\s]+([^.]{10,120})",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return match.group(1).strip().rstrip(".,;")
    # Fall back to the profile's own eligibility vocabulary rather than assuming
    # the applicant is a nonprofit.
    lowered = text.lower()
    for term in ORG_PROFILE["eligibility_terms"]:
        if term.lower() in lowered:
            return f"{term.capitalize()} (see post)"
    return "Check post for eligibility"


def parse_linkedin_post(
    raw_input: str,
    session: requests.Session | None = None,
) -> GrantOpportunity | None:
    """
    Main entry point.

    *raw_input* is whatever the user pasted — could be a LinkedIn URL,
    a raw LinkedIn post body, or a mix of both.

    Returns a ``GrantOpportunity`` ready for storage, or ``None`` if there
    is not enough useful content to parse.
    """
    raw_input = raw_input.strip()
    if not raw_input:
        return None

    linkedin_url = ""
    post_text = raw_input

    # If it's (or starts with) a LinkedIn URL, try to fetch the post
    if _is_linkedin_url(raw_input.split()[0]):
        linkedin_url = raw_input.split()[0]
        fetched = _extract_text_from_url(linkedin_url, session)
        if fetched and len(fetched) > 100:
            post_text = fetched
        else:
            # Use the rest of the pasted content as the post body fallback
            remainder = raw_input[len(linkedin_url):].strip()
            if remainder:
                post_text = remainder
            else:
                post_text = linkedin_url  # minimal — will score low

    if len(post_text) < 30:
        log.warning("LinkedIn post content too short to parse meaningfully.")
        return None

    title = _extract_title(post_text)
    deadline = _extract_deadline(post_text)
    funding = _extract_funding(post_text)
    eligibility = _extract_eligibility(post_text)
    source_url = _extract_source_url(post_text, linkedin_url)

    return GrantOpportunity(
        title=title[:250],
        source_name=_SOURCE_NAME,
        source_url=source_url,
        search_url=linkedin_url or "https://www.linkedin.com",
        summary=post_text[:1200],
        deadline=deadline,
        funding_amount=funding,
        eligibility=eligibility,
        location="Unspecified",
        status="LinkedIn Post",
        opportunity_id="",
        raw_text=post_text[:4000],
    )
