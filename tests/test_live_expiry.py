"""Grants found live are hidden when their own listing shows they have closed.

The discovery audit found 3 of 5 extracted dated deadlines had already passed,
all from a source that keeps old calls online. The deadlines below are the ones
it found.
"""
import unittest
from datetime import date
from unittest import mock

from grant_workspace import search
from grant_workspace.models import GrantOpportunity, SourceSearchRecord
from grant_workspace.search import SourceTarget, deadline_has_passed, listing_expiry

TODAY = date(2026, 11, 11)


def grant(title, deadline="Unknown", status="Listed"):
    return GrantOpportunity(title=title, source_name="Terra Viva Grants",
                            source_url="https://x/" + title.replace(" ", "-"), search_url="https://x",
                            summary="education youth", deadline=deadline, status=status)


class DeadlineTests(unittest.TestCase):
    def test_deadlines_the_audit_found_expired(self):
        for d in ("09 October 2026", "10 March 2024", "06 June 2019"):
            with self.subTest(d=d):
                self.assertTrue(deadline_has_passed(d, TODAY))

    def test_future_rolling_and_unknown_are_kept(self):
        for d in ("22 December 2026", "Jan 7, 2028", "Ongoing", "Rolling", "Unknown", "", "TBD"):
            with self.subTest(d=d):
                self.assertFalse(deadline_has_passed(d, TODAY))

    def test_ambiguous_numeric_date_kept_if_either_reading_is_open(self):
        # 06/12/2026: 12 June (passed) in US order, 6 December (open) elsewhere.
        self.assertFalse(deadline_has_passed("06/12/2026", TODAY))

    def test_ambiguous_numeric_date_dropped_when_both_readings_passed(self):
        # 03/04/2026: 4 March or 3 April, both before November.
        self.assertTrue(deadline_has_passed("03/04/2026", TODAY))

    def test_unambiguous_numeric_date(self):
        self.assertTrue(deadline_has_passed("10/15/25", TODAY))  # 15 is not a month

    def test_closed_status_is_expired_regardless_of_deadline(self):
        self.assertEqual(listing_expiry(grant("A", "Ongoing", status="Closed"), TODAY),
                         "status says closed")


class SearchIntegrationTests(unittest.TestCase):
    def test_expired_live_grants_are_hidden_and_reported(self):
        live = [grant("Open Youth Education Fund", "22 December 2026"),
                grant("Old Water Challenge", "06 June 2019")]
        record = SourceSearchRecord(source_name="Terra Viva Grants", query="q",
                                    attempted=True, result_count=2, notes="")
        with mock.patch.object(search, "DEFAULT_SOURCES", [SourceTarget("Terra Viva Grants", "https://x")]), \
             mock.patch.object(search, "_search_one_source", return_value=(live, record)), \
             mock.patch("grant_workspace.vector_store.GrantVectorStore", side_effect=RuntimeError("no store")), \
             mock.patch.object(search, "MINIMUM_PASSING_SCORE", -1):
            results, records = search.search_and_rank_grants("youth education", include_stored=False)
        titles = [g.title for g in results]
        self.assertIn("Open Youth Education Fund", titles)
        self.assertNotIn("Old Water Challenge", titles)
        notes = [r.notes for r in records if r.source_name == "Expired listings"]
        self.assertEqual(len(notes), 1)
        self.assertIn("1 grant(s) hidden", notes[0])


if __name__ == "__main__":
    unittest.main()
