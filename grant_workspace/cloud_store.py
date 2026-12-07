"""
grant_workspace/cloud_store.py
~~~~~~~~~~~~~~~~~~~~~~~~~
Shared Supabase cloud store for grant opportunities.

Uses Supabase's PostgREST REST API directly over ``requests`` — no supabase
Python package required.  This avoids the httpx/gotrue version conflicts that
arise on Python 3.14.

Credentials are read from Streamlit secrets (SUPABASE_URL, SUPABASE_KEY).

Table schema (run once in Supabase SQL editor):

    CREATE TABLE IF NOT EXISTS grant_opportunities (
      id TEXT PRIMARY KEY,
      title TEXT,
      source_name TEXT,
      source_url TEXT,
      search_url TEXT,
      summary TEXT,
      deadline TEXT DEFAULT 'Unknown',
      funding_amount TEXT DEFAULT 'Unknown',
      eligibility TEXT DEFAULT 'Unknown',
      location TEXT DEFAULT 'Unspecified',
      status TEXT DEFAULT 'Unknown',
      opportunity_id TEXT DEFAULT '',
      raw_text TEXT DEFAULT '',
      ranking_notes JSONB DEFAULT '[]',
      scoring_breakdown JSONB DEFAULT '{}',
      total_score FLOAT DEFAULT 0.0,
      created_at TIMESTAMPTZ DEFAULT NOW()
    );
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

import requests
import streamlit as st

from grant_workspace.models import GrantOpportunity

log = logging.getLogger(__name__)

_TABLE = "grant_opportunities"

# Status values that mean the opportunity is no longer open. Filtered
# server-side when selecting merge candidates; search.py re-checks client-side,
# so a server filter that silently misses one is still caught.
_CLOSED_STATUS_MARKERS = ("closed", "expired", "ended")


def _sanitize_id(raw: str) -> str:
    sanitized = re.sub(r"[^a-zA-Z0-9\-_:]", "_", raw)
    return sanitized[:512] or "unnamed"


def _get_credentials() -> tuple[str, str]:
    """
    Return (base_rest_url, anon_key) from Streamlit secrets.
    Raises RuntimeError with a clear message if not configured.
    """
    try:
        project_url: str = st.secrets["SUPABASE_URL"].rstrip("/")
        anon_key: str = st.secrets["SUPABASE_KEY"]
    except (KeyError, FileNotFoundError) as exc:
        raise RuntimeError(
            "Supabase credentials not found. Add SUPABASE_URL and SUPABASE_KEY "
            "to .streamlit/secrets.toml (local) or your host's secrets settings "
            "(Advanced settings on Streamlit Community Cloud)."
        ) from exc
    rest_url = f"{project_url}/rest/v1"
    return rest_url, anon_key


def _headers(anon_key: str, extra: dict | None = None) -> dict:
    h = {
        "apikey": anon_key,
        "Authorization": f"Bearer {anon_key}",
        "Content-Type": "application/json",
    }
    if extra:
        h.update(extra)
    return h


def _opportunity_to_row(op: GrantOpportunity) -> dict:
    return {
        "id": _sanitize_id(op.dedupe_key()),
        "title": op.title[:500],
        "source_name": op.source_name[:200],
        "source_url": op.source_url[:1000],
        "search_url": op.search_url[:1000],
        "summary": op.summary[:2000],
        "deadline": op.deadline[:200],
        "funding_amount": op.funding_amount[:200],
        "eligibility": op.eligibility[:500],
        "location": op.location[:200],
        "status": op.status[:200],
        "opportunity_id": op.opportunity_id[:200],
        "raw_text": op.raw_text[:4000],
        "ranking_notes": op.ranking_notes,
        "scoring_breakdown": op.scoring_breakdown,
        "total_score": float(op.total_score),
        "is_bookmarked": op.is_bookmarked,
    }


# Rows written by scripts/verify_supabase.py to test write access. They are
# deleted by the verifier when schema.sql grants that, but an older schema can
# leave one behind, and it must never appear as a grant.
PROBE_ID_PREFIX = "__verify__"


def _real_rows(rows: list[dict] | None) -> list[dict]:
    return [r for r in (rows or []) if not str(r.get("id") or "").startswith(PROBE_ID_PREFIX)]


def _row_to_opportunity(row: dict) -> GrantOpportunity:
    ranking_notes: Any = row.get("ranking_notes") or []
    scoring_breakdown: Any = row.get("scoring_breakdown") or {}
    if isinstance(ranking_notes, str):
        try:
            ranking_notes = json.loads(ranking_notes)
        except Exception:
            ranking_notes = []
    if isinstance(scoring_breakdown, str):
        try:
            scoring_breakdown = json.loads(scoring_breakdown)
        except Exception:
            scoring_breakdown = {}

    # A column that exists but is NULL comes back as None, and row.get(key,
    # default) returns that None rather than the default. One such row (a
    # partial insert, a hand-edited record) would then reach the UI as None and
    # crash every page that renders the cache, so coerce here.
    def text(key: str, default: str) -> str:
        value = row.get(key)
        return default if value is None else str(value)

    return GrantOpportunity(
        title=text("title", "Unknown"),
        source_name=text("source_name", "Cloud Cache"),
        source_url=text("source_url", ""),
        search_url=text("search_url", ""),
        summary=text("summary", ""),
        deadline=text("deadline", "Unknown"),
        funding_amount=text("funding_amount", "Unknown"),
        eligibility=text("eligibility", "Unknown"),
        location=text("location", "Unspecified"),
        status=text("status", "Unknown"),
        opportunity_id=text("opportunity_id", ""),
        raw_text=text("raw_text", ""),
        ranking_notes=ranking_notes,
        scoring_breakdown=scoring_breakdown,
        total_score=float(row.get("total_score") or 0.0),
        is_bookmarked=bool(row.get("is_bookmarked") or False),
        # Read back so stored grants can be aged out. Deliberately absent from
        # _opportunity_to_row: leaving it out of the upsert payload means an
        # update never overwrites the original discovery timestamp.
        created_at=str(row.get("created_at") or ""),
    )


class GrantCloudStore:
    """
    Shared Supabase-backed grant store.

    Uses the PostgREST REST API directly over ``requests`` — no supabase
    Python package required.  Interface is identical to the old local
    GrantVectorStore so no other files need changing.
    """

    def __init__(self) -> None:
        self._rest_url, self._key = _get_credentials()

    def _url(self, path: str = "") -> str:
        return f"{self._rest_url}/{_TABLE}{path}"

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------

    def upsert(self, opportunity: GrantOpportunity) -> None:
        """Insert or update a single opportunity."""
        row = _opportunity_to_row(opportunity)
        resp = requests.post(
            self._url(),
            headers=_headers(self._key, {"Prefer": "resolution=merge-duplicates,return=minimal"}),
            json=row,
            timeout=15,
        )
        if resp.status_code not in (200, 201, 204):
            log.warning("Supabase upsert failed %s: %s", resp.status_code, resp.text[:200])

    def upsert_many(self, opportunities: list[GrantOpportunity]) -> int:
        """Batch-upsert. Returns number of rows sent."""
        if not opportunities:
            return 0
            
        # Deduplicate by ID to prevent Postgres 'ON CONFLICT DO UPDATE' errors
        # if the same ID appears multiple times in the same batch
        unique_rows = {}
        for op in opportunities:
            row = _opportunity_to_row(op)
            unique_rows[row["id"]] = row
            
        rows = list(unique_rows.values())
        batch_size = 200
        sent = 0
        for i in range(0, len(rows), batch_size):
            batch = rows[i : i + batch_size]
            resp = requests.post(
                self._url(),
                headers=_headers(self._key, {"Prefer": "resolution=merge-duplicates,return=minimal"}),
                json=batch,
                timeout=30,
            )
            if resp.status_code in (200, 201, 204):
                sent += len(batch)
            else:
                log.warning("Supabase batch upsert failed %s: %s", resp.status_code, resp.text[:200])
        log.info("Upserted %d opportunities to Supabase.", sent)
        return sent

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    def _get_rows(self, params: dict) -> list[dict] | None:
        """Run a select. Returns None on failure so callers can distinguish a
        failed query from a genuinely empty table."""
        try:
            resp = requests.get(
                self._url(),
                headers=_headers(self._key, {"Prefer": "count=none"}),
                params=params,
                timeout=20,
            )
            if resp.status_code != 200:
                log.warning("Supabase select failed %s: %s", resp.status_code, resp.text[:200])
                return None
            return resp.json()
        except Exception as exc:
            log.warning("Could not load from Supabase: %s", exc)
            return None

    def load_all(self, limit: int = 2000) -> list[GrantOpportunity]:
        """Return stored opportunities, ordered by score descending.

        This backs the browse view, so it deliberately returns everything,
        including grants that have since closed.
        """
        rows = self._get_rows({"select": "*", "order": "total_score.desc", "limit": str(limit)})
        return [_row_to_opportunity(r) for r in _real_rows(rows)]

    def load_for_merge(
        self,
        limit: int = 500,
        discovered_since: str | None = None,
        exclude_closed: bool = True,
    ) -> list[GrantOpportunity]:
        """Candidates for merging into a live search.

        Ordered by discovery time, newest first, NOT by persisted score. The
        merge re-ranks every candidate against the current funding goal, so the
        stored score says nothing about relevance now; ordering by it would let
        high-scoring stale rows crowd recent finds out of the row budget.

        Age and closed-status filters run server-side so that budget is spent on
        rows that can actually be used. Deadline expiry stays client-side because
        deadline is free text and cannot be compared in SQL.
        """
        base = {"select": "*", "order": "created_at.desc", "limit": str(limit)}
        params = dict(base)
        if discovered_since:
            # Keep rows whose timestamp is missing rather than silently dropping
            # them; the client-side age check leaves those alone too.
            params["or"] = f"(created_at.gte.{discovered_since},created_at.is.null)"
        if exclude_closed:
            clauses = ",".join(f"status.not.ilike.*{m}*" for m in _CLOSED_STATUS_MARKERS)
            params["and"] = f"({clauses})"

        rows = self._get_rows(params)
        if rows is None and params != base:
            # A filter the server rejects must not silently disable the merge.
            log.warning("Filtered merge query failed; retrying without filters.")
            rows = self._get_rows(base)
        return [_row_to_opportunity(r) for r in _real_rows(rows)]

    def semantic_search(self, query: str, n_results: int = 50) -> list[GrantOpportunity]:
        """
        Return top-n relevant cached grants for *query*.
        Uses Postgres full-text search on title+summary, falls back to
        top-scored records if FTS returns nothing.
        """
        # Try full-text search on title
        try:
            resp = requests.get(
                self._url(),
                headers=_headers(self._key),
                params={
                    "select": "*",
                    "or": f"(title.ilike.*{query[:50]}*,summary.ilike.*{query[:50]}*)",
                    "order": "total_score.desc",
                    "limit": str(n_results),
                },
                timeout=20,
            )
            if resp.status_code == 200 and resp.json():
                return [_row_to_opportunity(r) for r in _real_rows(resp.json())]
        except Exception:
            pass

        # Fall back to top-scored
        return self.load_all()[:n_results]

    def get_bookmarked_grants(self) -> list[GrantOpportunity]:
        try:
            resp = requests.get(
                self._url(),
                headers=_headers(self._key, {"Prefer": "count=none"}),
                params={
                    "select": "*",
                    "is_bookmarked": "eq.true",
                    "order": "total_score.desc",
                },
                timeout=20,
            )
            if resp.status_code == 200:
                return [_row_to_opportunity(r) for r in _real_rows(resp.json())]
        except Exception as exc:
            log.warning("Could not load bookmarks: %s", exc)
        return []

    def count(self) -> int:
        """Total number of stored grant opportunities."""
        try:
            resp = requests.get(
                self._url(),
                headers=_headers(self._key, {"Prefer": "count=exact"}),
                params={"select": "id", "limit": "1", "id": f"not.like.{PROBE_ID_PREFIX}*"},
                timeout=10,
            )
            content_range = resp.headers.get("Content-Range", "")
            if "/" in content_range:
                total = content_range.split("/")[-1]
                if total != "*":
                    return int(total)
            return len(resp.json()) if resp.status_code == 200 else 0
        except Exception:
            return 0
