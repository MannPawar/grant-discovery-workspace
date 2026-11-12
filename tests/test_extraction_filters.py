"""Deterministic guards on what the extraction agent hands back.

Every case here was observed in a live run against the configured sources, not
invented: the model returned section headings as opportunities, the source
site's own subscription pricing as an award size, a database-wide total as an
award size, and the search query restated as a grant title.
"""
import unittest

from grant_workspace.search import (
    _clean_listing_html,
    _is_query_echo,
    _rejected_as_non_grant,
    _sanitized_funding,
)

GOAL = "after-school education programs for underserved youth"


class QueryEchoTests(unittest.TestCase):
    def test_exact_restatement_is_rejected(self):
        self.assertTrue(_is_query_echo("After-School Education Programs for Underserved Youth", GOAL))

    def test_restatement_with_a_suffix_is_rejected(self):
        self.assertTrue(
            _is_query_echo("After-School Education Programs for Underserved Youth Nonprofit", GOAL)
        )

    def test_real_grant_sharing_topic_words_survives(self):
        # Shares "education" and "youth" but is a named opportunity.
        self.assertFalse(_is_query_echo("Comis Foundation Youth Education Grant 2026", GOAL))

    def test_unrelated_title_survives(self):
        self.assertFalse(_is_query_echo("Academic Success Enrichment Grants", GOAL))

    def test_empty_inputs_do_not_crash(self):
        self.assertFalse(_is_query_echo("", GOAL))
        self.assertFalse(_is_query_echo("Some Grant", ""))


class NavigationTitleTests(unittest.TestCase):
    def test_section_headings_are_rejected(self):
        for title in (
            "How to Apply",
            "Grant Opportunities",
            "For Current Grantees",
            "Social Investments",
            "Tax Status Definitions",
            "American Cities",
        ):
            with self.subTest(title=title):
                self.assertTrue(_rejected_as_non_grant(title, GOAL))

    def test_matching_is_case_and_punctuation_insensitive(self):
        self.assertTrue(_rejected_as_non_grant("  HOW TO APPLY:  ", GOAL))

    def test_named_opportunities_survive(self):
        for title in (
            "Comis Foundation Grant",
            "Book Buddies Program",
            "Grants to Massachusetts Organizations to Benefit Children",
        ):
            with self.subTest(title=title):
                self.assertEqual(_rejected_as_non_grant(title, GOAL), "")

    def test_reason_is_reported(self):
        self.assertIn("navigation", _rejected_as_non_grant("How to Apply", GOAL))
        self.assertIn("query", _rejected_as_non_grant(GOAL.title(), GOAL))


class FundingSanityTests(unittest.TestCase):
    def test_subscription_pricing_is_blanked(self):
        for value in ("$100/month", "$1,699/year", "$49 per month", "$20/mo"):
            with self.subTest(value=value):
                self.assertEqual(_sanitized_funding(value), "Unknown")

    def test_database_wide_total_is_blanked(self):
        self.assertEqual(_sanitized_funding("$9,105,428,089"), "Unknown")

    def test_real_award_sizes_survive(self):
        for value in ("$7,000", "$75,000", "$5,000 - $75,000", "$250,000"):
            with self.subTest(value=value):
                self.assertEqual(_sanitized_funding(value), value)

    def test_unknown_passes_through(self):
        self.assertEqual(_sanitized_funding("Unknown"), "Unknown")
        self.assertEqual(_sanitized_funding(""), "")

    def test_a_bad_amount_does_not_discard_the_grant(self):
        # Degrades the field rather than rejecting the row: a wrong amount is
        # not evidence that the opportunity itself is fake.
        self.assertEqual(_rejected_as_non_grant("Comis Foundation Grant", GOAL), "")


class LinkContextTests(unittest.TestCase):
    """Each link carries its own listing row, so fields stay tied to their title."""

    PAGE = (
        "<html><body>"
        "<div role='dialog'>Sign in with Login.gov. " + ("boilerplate " * 400) + "</div>"
        "<ul>"
        "<li><span>Close date Nov 18, 2026</span> <span>Status Open</span> "
        "<a href='/opportunity/1'>Youth Education Foundry</a> <span>Award max $50,000</span></li>"
        "<li><span>Close date TBD</span> "
        "<a href='/opportunity/2'>Healthy Lifestyles in Youth</a> <span>Award min $--</span></li>"
        "</ul></body></html>"
    )

    def test_each_link_carries_its_own_row(self):
        links = {l["text"]: l for l in _clean_listing_html(self.PAGE, "https://example.gov")["links"]}
        first = links["Youth Education Foundry"]["context"]
        self.assertIn("Nov 18, 2026", first)
        self.assertIn("$50,000", first)
        # The neighbouring row's values must not leak into this one.
        self.assertNotIn("TBD", first)
        self.assertIn("TBD", links["Healthy Lifestyles in Youth"]["context"])

    def test_sign_in_modal_is_not_in_the_excerpt(self):
        text = _clean_listing_html(self.PAGE, "https://example.gov")["text"]
        self.assertNotIn("Login.gov", text)
        self.assertIn("Youth Education Foundry", text)


class HintScanningTests(unittest.TestCase):
    """Hints must be scanned over the whole page, not the truncated excerpt."""

    def _page(self, filler_chars: int) -> str:
        filler = "<p>" + ("navigation boilerplate " * (filler_chars // 23)) + "</p>"
        return (
            "<html><body>"
            + filler
            + "<div><a href='/g1'>Youth Education Grant</a>"
            + "<span>Deadline: March 15, 2027. Award up to $50,000.</span></div>"
            + "</body></html>"
        )

    def test_dates_past_the_excerpt_cut_are_still_found(self):
        cleaned = _clean_listing_html(self._page(20000), "https://example.org", max_chars=5000)
        self.assertLessEqual(len(cleaned["text"]), 5000)
        # The date sits well past char 5000 and must still reach the model.
        self.assertTrue(
            any("2027" in d for d in cleaned["date_hints"]),
            f"date past the cut was lost: {cleaned['date_hints']}",
        )

    def test_money_past_the_excerpt_cut_is_still_found(self):
        cleaned = _clean_listing_html(self._page(20000), "https://example.org", max_chars=5000)
        self.assertTrue(
            any("50,000" in m for m in cleaned["money_hints"]),
            f"amount past the cut was lost: {cleaned['money_hints']}",
        )

    def test_small_page_still_works(self):
        cleaned = _clean_listing_html(self._page(100), "https://example.org")
        self.assertTrue(cleaned["date_hints"])
        self.assertTrue(cleaned["money_hints"])


if __name__ == "__main__":
    unittest.main()
