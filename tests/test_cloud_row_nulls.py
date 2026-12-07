"""A stored row with NULL columns must load as usable strings, not None.

Regression: a partially filled row (written by scripts/verify_supabase.py) had a
NULL source_url, which reached st.link_button as None and crashed every page
that rendered the grant cache, including the hosted app's front page.
"""
import unittest

from grant_workspace.cloud_store import _row_to_opportunity


class RowNullTests(unittest.TestCase):
    def test_null_columns_become_defaults(self):
        row = {"id": "x", "title": "verification probe", "source_name": "verify",
               "source_url": None, "summary": None, "deadline": None,
               "funding_amount": None, "eligibility": None, "location": None,
               "status": None, "raw_text": None, "total_score": None,
               "is_bookmarked": None, "ranking_notes": None, "scoring_breakdown": None}
        op = _row_to_opportunity(row)
        self.assertEqual(op.source_url, "")
        self.assertEqual(op.summary, "")
        self.assertEqual(op.deadline, "Unknown")
        self.assertEqual(op.funding_amount, "Unknown")
        self.assertEqual(op.total_score, 0.0)
        self.assertFalse(op.is_bookmarked)
        self.assertEqual(op.ranking_notes, [])
        self.assertEqual(op.scoring_breakdown, {})

    def test_present_values_are_kept(self):
        op = _row_to_opportunity({"title": "T", "source_url": "https://example.org",
                                  "deadline": "2027-03-15", "total_score": 7.1})
        self.assertEqual(op.source_url, "https://example.org")
        self.assertEqual(op.deadline, "2027-03-15")
        self.assertAlmostEqual(op.total_score, 7.1)


class ProbeRowTests(unittest.TestCase):
    def test_verifier_probe_rows_are_hidden(self):
        from grant_workspace.cloud_store import _real_rows
        rows = [{"id": "__verify__abc123", "title": "verification probe"},
                {"id": "a1b2c3", "title": "Real grant"},
                {"id": None, "title": "No id"}]
        self.assertEqual([r["title"] for r in _real_rows(rows)], ["Real grant", "No id"])
        self.assertEqual(_real_rows(None), [])


if __name__ == "__main__":
    unittest.main()
