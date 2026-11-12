"""Are discovered grants real, live, current, and correctly extracted?

Audits the same sample the weight-sensitivity analysis uses
(evaluation/results/grant_sample.json). Every check is verified against the
source page itself, not judged by a language model: the paper argues that model
judges are biased (Zheng et al., 2023), so this audit does not use one.

For each unique grant:
  link        does the grant's URL load (2xx), fail, or refuse automated access?
  specific    is it a distinct opportunity page, or the listing/home page itself?
  title       do the title's content words appear in the source evidence?
  deadline    if one was extracted, does that date appear in the evidence, and
              has it already passed?
  funding     if an amount was extracted, does that figure appear in the evidence?
  echo        does the model-written summary contain words from the user's
              funding goal that the source evidence never uses?

Evidence = the grant's own page + its listing page + the listing text captured
at extraction time. "Unverifiable" (page blocked or empty) is reported
separately from "not found", so a site blocking scrapers does not count against
extraction accuracy.

Whether a grant is a good fit is a human judgement. accuracy_audit_grants.csv
has an empty column for it.

    python evaluation/accuracy_audit.py
"""
from __future__ import annotations

import csv
import json
import pathlib
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.parse import urlparse

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bs4 import BeautifulSoup  # noqa: E402

from grant_workspace.search import (  # noqa: E402
    _QUERY_FILLER,
    _QUERY_STOPWORDS,
    build_session,
    compact,
    deadline_is_rolling,
    parse_deadline_date,
    parse_money_value,
    tokenize,
)

RESULTS = ROOT / "evaluation" / "results"
TODAY = date.today()
BLOCK_MARKERS = ("just a moment", "cf-chl", "captcha", "access denied", "attention required")
DATE_RE = re.compile(
    r"\d{4}-\d{1,2}-\d{1,2}|\d{1,2}/\d{1,2}/\d{2,4}"
    r"|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4}"
    r"|\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{4}",
    re.I,
)
MONEY_RE = re.compile(r"\$\s?[\d,]+(?:\.\d+)?(?:\s?(?:million|m|k|thousand))?", re.I)
UNKNOWN = {"", "unknown", "unspecified", "none", "n/a", "not specified", "listed"}


def content(text: str) -> set[str]:
    return {t for t in tokenize((text or "").lower())
            if len(t) > 2 and t not in _QUERY_STOPWORDS and t not in _QUERY_FILLER}


def fetch(session, url: str) -> dict:
    try:
        r = session.get(url, timeout=20)
        head = r.text[:4000].lower()
        blocked = r.status_code in (401, 403, 429) or any(m in head for m in BLOCK_MARKERS)
        text = "" if blocked else compact(BeautifulSoup(r.text, "html.parser").get_text(" ", strip=True))
        return {"status": r.status_code, "blocked": blocked, "text": text, "final": r.url}
    except Exception as exc:
        return {"status": f"error:{type(exc).__name__}", "blocked": False, "text": "", "final": url}


def money_values(text: str) -> set[float]:
    out = set()
    for m in MONEY_RE.findall(text or ""):
        v = parse_money_value(m)
        low = m.lower()
        if "million" in low or low.rstrip().endswith("m"):
            v *= 1_000_000
        elif "thousand" in low or low.rstrip().endswith("k"):
            v *= 1_000
        if v:
            out.add(round(v))
    return out


def page_dates(text: str) -> set[date]:
    return {d for d in (parse_deadline_date(m) for m in DATE_RE.findall(text or "")) if d}


def page_type(url: str, listing_url: str) -> str:
    """What kind of page the grant's link points at, from explicit URL rules.

    Rules are per URL pattern and deliberately visible, so the classification
    can be read and disputed rather than trusted. A first version only rejected
    a URL identical to the listing, and so counted Instrumentl's SEO category
    pages and blog articles about calls as opportunities.
    """
    u = url.lower().rstrip("/")
    path = urlparse(u).path
    if u == listing_url.lower().rstrip("/") or not path.strip("/"):
        return "listing page"
    if "/opportunity/" in path or "/grant-details/" in path:
        return "opportunity"
    if "instrumentl.com/browse-grants/" in u:
        return "category page"  # aggregates many funders under a topic
    if "proposalsforngos.com" in u:
        return "secondary write-up"  # a third party describing the call, not the funder's own page
    if path.endswith(("-grants", "grant-opportunities", "funding-opportunities")) or "/category/" in path:
        return "category page"
    return "opportunity"


def source_part(raw_text: str) -> str:
    """The part of raw_text that came from the source page.

    raw_text ends with the model's own extracted JSON (title, deadline, amount,
    summary). Counting that as evidence makes every check compare the model's
    output with itself and pass by construction, which the first run of this
    audit did: 100% on every check. Only the source text before it is kept.
    """
    raw = raw_text or ""
    cut = raw.find("\n\n{")
    if cut >= 0:
        return raw[:cut]
    return "" if raw.lstrip().startswith(("{", "[manual mode]")) else raw


def audit_one(g: dict, page: dict, listing: dict) -> dict:
    # Two tiers of evidence. A title appearing in the listing is real evidence
    # the grant exists, so title grounding may use the listing. Field checks may
    # NOT: a search-results page shows the user's own query words and every
    # other grant's dates and amounts, so a deadline would "verify" against a
    # neighbour's row and goal words in a summary could never count as echoed.
    # Fields are checked against the grant's own page only.
    listing_evidence = " ".join([page["text"], listing["text"], source_part(g.get("raw_text", ""))]).lower()
    evidence = page["text"].lower()
    evidence_tokens = tokenize(evidence)
    verifiable = bool(page["text"])

    # link
    if page["blocked"]:
        link = "blocked"
    elif isinstance(page["status"], int) and page["status"] < 400:
        link = "live"
    else:
        link = f"dead ({page['status']})"

    kind = page_type(g["source_url"], g["search_url"])

    # title grounding: share of the title's content words present in evidence
    title_terms = content(g["title"])
    title_share = (len(title_terms & tokenize(listing_evidence)) / len(title_terms)) if title_terms else 0.0
    title = ("unverifiable" if not listing_evidence.strip() else
             "grounded" if title_share >= 0.7 else "partial" if title_share >= 0.4 else "not found")

    # deadline
    dl_raw = (g.get("deadline") or "").strip()
    if dl_raw.lower() in UNKNOWN:
        deadline, expired = "not extracted", None
    elif deadline_is_rolling(dl_raw):
        deadline, expired = "rolling", False  # a real answer, not a parse failure
    else:
        parsed = parse_deadline_date(dl_raw)
        if parsed is None:
            deadline, expired = "unparseable", None
        elif not verifiable:
            deadline, expired = "unverifiable", parsed < TODAY
        else:
            deadline = "verified" if parsed in page_dates(evidence) else "not on page"
            expired = parsed < TODAY

    # funding
    fd_raw = (g.get("funding_amount") or "").strip()
    if fd_raw.lower() in UNKNOWN:
        funding = "not extracted"
    else:
        claimed = money_values(fd_raw)
        if not claimed:
            funding = "unparseable"
        elif not verifiable:
            funding = "unverifiable"
        else:
            funding = "verified" if claimed <= money_values(evidence) else "not on page"

    # summary echo: goal words in the model's summary that the evidence never uses
    goal_terms = content(g["goal"])
    summary_terms = content(g.get("summary", ""))
    echoed = sorted((goal_terms & summary_terms) - evidence_tokens) if verifiable else []

    return {
        "title": g["title"], "source": g["source_name"], "url": g["source_url"],
        "goal": g["goal"], "link": link, "page_type": kind,
        "title_check": title, "title_share": round(title_share, 2),
        "deadline": dl_raw or "Unknown", "deadline_check": deadline, "expired": expired,
        "funding": fd_raw or "Unknown", "funding_check": funding,
        "summary_echo": ", ".join(echoed),
        "human_relevant": "",  # for a person to fill: is this a real, applicable opportunity?
    }


def share(rows, key, value):
    hits = sum(1 for r in rows if r[key] == value)
    return f"{hits}/{len(rows)} ({hits / len(rows):.0%})" if rows else "n/a"


def main() -> None:
    sample = json.loads((RESULTS / "grant_sample.json").read_text(encoding="utf-8"))
    unique, seen = [], set()
    for g in sample["grants"]:
        key = g["source_url"].rstrip("/").lower()
        if key not in seen:
            seen.add(key)
            unique.append(g)

    session = build_session()
    urls = sorted({g["source_url"] for g in unique} | {g["search_url"] for g in unique})
    with ThreadPoolExecutor(max_workers=8) as pool:
        pages = dict(zip(urls, pool.map(lambda u: fetch(session, u), urls)))

    rows = [audit_one(g, pages[g["source_url"]], pages[g["search_url"]]) for g in unique]

    with (RESULTS / "accuracy_audit_grants.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    verifiable = [r for r in rows if r["title_check"] != "unverifiable"]
    kinds = {}
    for r in rows:
        kinds[r["page_type"]] = kinds.get(r["page_type"], 0) + 1
    dl = [r for r in rows if r["deadline_check"] not in ("not extracted",)]
    dl_checkable = [r for r in dl if r["deadline_check"] in ("verified", "not on page")]
    fd = [r for r in rows if r["funding_check"] != "not extracted"]
    fd_checkable = [r for r in fd if r["funding_check"] in ("verified", "not on page")]
    echo = [r for r in verifiable if r["summary_echo"]]
    expired = [r for r in rows if r["expired"]]

    summary = {
        "sample": {"model": sample["model"], "collected_at": sample["collected_at"],
                   "audited_on": TODAY.isoformat(), "unique_grants": len(rows)},
        "link_live": share(rows, "link", "live"),
        "link_blocked": share(rows, "link", "blocked"),
        "page_types": kinds,
        "deadline_rolling": share(dl, "deadline_check", "rolling") if dl else "n/a",
        "title_grounded": share(verifiable, "title_check", "grounded"),
        "title_not_found": share(verifiable, "title_check", "not found"),
        "deadline_extracted": f"{len(dl)}/{len(rows)}",
        "deadline_verified": share(dl_checkable, "deadline_check", "verified"),
        "deadline_expired": f"{len(expired)} of {len(dl)} extracted",
        "funding_extracted": f"{len(fd)}/{len(rows)}",
        "funding_verified": share(fd_checkable, "funding_check", "verified"),
        "summary_goal_echo": f"{len(echo)}/{len(verifiable)}",
    }
    (RESULTS / "accuracy_audit.json").write_text(json.dumps({"summary": summary, "grants": rows}, indent=1),
                                                 encoding="utf-8")
    report = render(summary, rows)
    (RESULTS / "accuracy_audit.md").write_text(report, encoding="utf-8")
    print(report)


def render(s: dict, rows: list[dict]) -> str:
    out = ["# Discovery accuracy audit", "",
           f"{s['sample']['unique_grants']} unique grants from `grant_sample.json` "
           f"(model `{s['sample']['model']}`, collected {s['sample']['collected_at']}), "
           f"audited against their live source pages on {s['sample']['audited_on']}. "
           "No language model is used in any check.", "",
           "| Check | Result |", "|---|---|",
           f"| Link loads | {s['link_live']} |",
           f"| Link blocked to automated access | {s['link_blocked']} |",
           *[f"| Page type: {k} | {v}/{s['sample']['unique_grants']} "
             f"({v / s['sample']['unique_grants']:.0%}) |"
             for k, v in sorted(s["page_types"].items(), key=lambda kv: -kv[1])],
           f"| Title grounded in source (≥70% of its words on the page) | {s['title_grounded']} |",
           f"| Title not found in source | {s['title_not_found']} |",
           f"| Deadline extracted | {s['deadline_extracted']} |",
           f"| Extracted deadline is rolling / ongoing | {s['deadline_rolling']} |",
           f"| Extracted dated deadline appears on the grant's page | {s['deadline_verified']} |",
           f"| Extracted deadline already passed | {s['deadline_expired']} |",
           f"| Award amount extracted | {s['funding_extracted']} |",
           f"| Extracted amount appears on the page | {s['funding_verified']} |",
           f"| Summary contains goal words the source never uses | {s['summary_goal_echo']} |",
           "", "## By source", "",
           "| Source | Grants | Live | Title grounded | Deadline | Amount |", "|---|---|---|---|---|---|"]
    by_src: dict[str, list] = {}
    for r in rows:
        by_src.setdefault(r["source"], []).append(r)
    for src, rs in sorted(by_src.items(), key=lambda kv: -len(kv[1])):
        out.append(f"| {src} | {len(rs)} | {sum(r['link'] == 'live' for r in rs)} | "
                   f"{sum(r['title_check'] == 'grounded' for r in rs)} | "
                   f"{sum(r['deadline_check'] != 'not extracted' for r in rs)} | "
                   f"{sum(r['funding_check'] != 'not extracted' for r in rs)} |")
    echoes = [r for r in rows if r["summary_echo"]]
    if echoes:
        out += ["", "## Summaries that echo the goal", "",
                "Goal words in the model-written summary that never appear in the source.", ""]
        out += [f"- **{r['title'][:70]}** ({r['source']}): {r['summary_echo']}" for r in echoes[:12]]
    problems = [r for r in rows if r["title_check"] == "not found" or r["deadline_check"] == "not on page"
                or r["funding_check"] == "not on page" or r["expired"]]
    if problems:
        out += ["", "## Individual failures", "", "| Grant | Source | Problem |", "|---|---|---|"]
        for r in problems:
            why = []
            if r["title_check"] == "not found":
                why.append("title not in source")
            if r["deadline_check"] == "not on page":
                why.append(f"deadline {r['deadline']!r} not on page")
            if r["expired"]:
                why.append(f"deadline {r['deadline']!r} passed")
            if r["funding_check"] == "not on page":
                why.append(f"amount {r['funding']!r} not on page")
            out.append(f"| {r['title'][:60]} | {r['source']} | {'; '.join(why)} |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    main()
