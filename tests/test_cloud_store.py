"""Query-construction tests for the Supabase/PostgREST layer.

No live database is involved: requests.get is replaced so the exact params the
store would send can be asserted. That is the part worth pinning, because a
malformed filter silently returns nothing rather than erroring loudly.
"""
import unittest
from unittest import mock

from grant_workspace import cloud_store
from grant_workspace.cloud_store import GrantCloudStore


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload if payload is not None else []
        self.text = text
        self.headers = {}

    def json(self):
        return self._payload


def make_store():
    with mock.patch.object(
        cloud_store, "_get_credentials", return_value=("https://x.supabase.co/rest/v1", "key")
    ):
        return GrantCloudStore()


class LoadForMergeQueryTests(unittest.TestCase):
    def setUp(self):
        self.store = make_store()

    def _capture(self, response=None):
        calls = []

        def fake_get(url, headers=None, params=None, timeout=None):
            calls.append(params)
            return response if response is not None else FakeResponse()

        return calls, fake_get

    def test_orders_by_discovery_time_not_persisted_score(self):
        """Merge candidates must not be chosen by stored score: the merge
        re-ranks everything, so a stale high scorer would crowd out recent finds."""
        calls, fake_get = self._capture()
        with mock.patch.object(cloud_store.requests, "get", fake_get):
            self.store.load_for_merge(limit=500)
        self.assertEqual(calls[0]["order"], "created_at.desc")
        self.assertEqual(calls[0]["limit"], "500")

    def test_age_filter_is_pushed_server_side_and_keeps_null_timestamps(self):
        calls, fake_get = self._capture()
        with mock.patch.object(cloud_store.requests, "get", fake_get):
            self.store.load_for_merge(discovered_since="2025-06-15T00:00:00+00:00")
        self.assertEqual(
            calls[0]["or"],
            "(created_at.gte.2025-06-15T00:00:00+00:00,created_at.is.null)",
        )

    def test_closed_statuses_are_excluded_server_side(self):
        calls, fake_get = self._capture()
        with mock.patch.object(cloud_store.requests, "get", fake_get):
            self.store.load_for_merge(exclude_closed=True)
        clause = calls[0]["and"]
        for marker in ("closed", "expired", "ended"):
            self.assertIn(f"status.not.ilike.*{marker}*", clause)

    def test_no_filters_when_disabled(self):
        calls, fake_get = self._capture()
        with mock.patch.object(cloud_store.requests, "get", fake_get):
            self.store.load_for_merge(discovered_since=None, exclude_closed=False)
        self.assertNotIn("or", calls[0])
        self.assertNotIn("and", calls[0])

    def test_rejected_filter_falls_back_instead_of_disabling_the_merge(self):
        """A server that rejects the filter syntax must not silently turn the
        stored-grant merge off."""
        calls = []
        responses = [
            FakeResponse(status_code=400, text="bad filter"),
            FakeResponse(status_code=200, payload=[{"title": "Recovered", "total_score": 1.0}]),
        ]

        def fake_get(url, headers=None, params=None, timeout=None):
            calls.append(params)
            return responses[len(calls) - 1]

        with mock.patch.object(cloud_store.requests, "get", fake_get):
            result = self.store.load_for_merge(
                discovered_since="2025-06-15T00:00:00+00:00", exclude_closed=True
            )

        self.assertEqual(len(calls), 2, "expected a retry after the filtered query failed")
        self.assertIn("and", calls[0])
        self.assertNotIn("and", calls[1])
        self.assertNotIn("or", calls[1])
        self.assertEqual([g.title for g in result], ["Recovered"])

    def test_no_infinite_retry_when_unfiltered_query_also_fails(self):
        calls = []

        def fake_get(url, headers=None, params=None, timeout=None):
            calls.append(params)
            return FakeResponse(status_code=500, text="down")

        with mock.patch.object(cloud_store.requests, "get", fake_get):
            result = self.store.load_for_merge(exclude_closed=True)

        self.assertEqual(len(calls), 2)
        self.assertEqual(result, [])


class LoadAllTests(unittest.TestCase):
    def test_browse_view_still_returns_everything_by_score(self):
        store = make_store()
        calls = []

        def fake_get(url, headers=None, params=None, timeout=None):
            calls.append(params)
            return FakeResponse()

        with mock.patch.object(cloud_store.requests, "get", fake_get):
            store.load_all()

        self.assertEqual(calls[0]["order"], "total_score.desc")
        self.assertNotIn("and", calls[0])
        self.assertNotIn("or", calls[0])


class RoundTripTests(unittest.TestCase):
    def test_created_at_is_read_but_never_written(self):
        """Writing it back would reset the age clock on every re-discovery and
        stop age-out from ever firing."""
        row = {"title": "T", "created_at": "2025-01-01T00:00:00+00:00", "total_score": 1.0}
        op = cloud_store._row_to_opportunity(row)
        self.assertEqual(op.created_at, "2025-01-01T00:00:00+00:00")
        self.assertNotIn("created_at", cloud_store._opportunity_to_row(op))

    def test_runtime_marker_is_not_persisted(self):
        row = {"title": "T", "total_score": 1.0}
        op = cloud_store._row_to_opportunity(row)
        op.from_store = True
        self.assertNotIn("from_store", cloud_store._opportunity_to_row(op))


if __name__ == "__main__":
    unittest.main()
