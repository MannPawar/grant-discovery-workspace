import unittest
from datetime import date, datetime, timedelta

from grant_workspace.models import GrantOpportunity
from grant_workspace.search import (
    deadline_is_rolling,
    parse_deadline_date,
    stored_grant_staleness,
)

TODAY = date(2026, 6, 15)


def grant(**kwargs) -> GrantOpportunity:
    base = dict(
        title="Test Grant",
        source_name="Test",
        source_url="https://example.com/grant",
        search_url="https://example.com/search",
        summary="A grant.",
    )
    base.update(kwargs)
    return GrantOpportunity(**base)


class DeadlineParsingTests(unittest.TestCase):
    def test_parses_common_formats(self):
        cases = {
            "2026-10-31": date(2026, 10, 31),
            "10/31/2026": date(2026, 10, 31),
            "October 31, 2026": date(2026, 10, 31),
            "Oct 31 2026": date(2026, 10, 31),
            "31 October 2026": date(2026, 10, 31),
            "Deadline: October 31, 2026 (5pm ET)": date(2026, 10, 31),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_deadline_date(text), expected)

    def test_month_only_resolves_to_end_of_month(self):
        """October 2026 must not read as expired on 2 October 2026."""
        self.assertEqual(parse_deadline_date("October 2026"), date(2026, 10, 31))
        self.assertEqual(parse_deadline_date("February 2026"), date(2026, 2, 28))

    def test_unparseable_returns_none(self):
        for text in ("", "Unknown", "Unknown (check post)", "See post", "ASAP", "TBD"):
            with self.subTest(text=text):
                self.assertIsNone(parse_deadline_date(text))

    def test_rolling_markers(self):
        for text in ("Ongoing", "Rolling basis", "Open until filled", "No deadline"):
            with self.subTest(text=text):
                self.assertTrue(deadline_is_rolling(text))
        self.assertFalse(deadline_is_rolling("October 31, 2026"))


class StalenessTests(unittest.TestCase):
    def test_past_deadline_is_stale(self):
        reason = stored_grant_staleness(grant(deadline="2026-01-31"), today=TODAY)
        self.assertIn("deadline passed", reason)

    def test_future_deadline_is_kept(self):
        self.assertEqual(stored_grant_staleness(grant(deadline="2026-12-31"), today=TODAY), "")

    def test_closed_status_is_stale(self):
        self.assertEqual(
            stored_grant_staleness(grant(deadline="2026-12-31", status="Closed"), today=TODAY),
            "status says closed",
        )

    def test_rolling_deadline_never_expires(self):
        self.assertEqual(stored_grant_staleness(grant(deadline="Ongoing"), today=TODAY), "")

    def test_unparseable_deadline_is_not_treated_as_expired(self):
        """Conservative bias: unknown must never mean expired."""
        self.assertEqual(stored_grant_staleness(grant(deadline="Unknown"), today=TODAY), "")

    def test_age_out_catches_grants_with_no_usable_deadline(self):
        old = (datetime(2026, 6, 15) - timedelta(days=400)).isoformat()
        reason = stored_grant_staleness(
            grant(deadline="Unknown", created_at=old), today=TODAY, max_age_days=365
        )
        self.assertIn("discovered", reason)

    def test_age_out_disabled_by_zero(self):
        old = (datetime(2026, 6, 15) - timedelta(days=400)).isoformat()
        self.assertEqual(
            stored_grant_staleness(
                grant(deadline="Unknown", created_at=old), today=TODAY, max_age_days=0
            ),
            "",
        )

    def test_recent_grant_survives_age_check(self):
        recent = (datetime(2026, 6, 15) - timedelta(days=10)).isoformat()
        self.assertEqual(
            stored_grant_staleness(
                grant(deadline="Unknown", created_at=recent), today=TODAY, max_age_days=365
            ),
            "",
        )

    def test_postgres_timestamptz_is_parsed(self):
        old = "2024-01-05T18:00:52.123456+00:00"
        reason = stored_grant_staleness(
            grant(deadline="Unknown", created_at=old), today=TODAY, max_age_days=365
        )
        self.assertIn("discovered", reason)


if __name__ == "__main__":
    unittest.main()
