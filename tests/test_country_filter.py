"""Country filter semantics.

"Global / International" is the interface's no-filter option. It must never
exclude anything. Specific countries do gate, because excluding grants that
name none of them is the point of selecting them.
"""
import unittest

from grant_workspace.models import GrantOpportunity
from grant_workspace.search import rank_opportunity

GOAL = "community education access"


def grant(summary, location="Unspecified", title="Community Education Grant"):
    return GrantOpportunity(
        title=title,
        source_name="Test",
        source_url="https://example.com/grant",
        search_url="https://example.com/search",
        summary=summary,
        eligibility="501(c)(3) nonprofit organizations",
        location=location,
        raw_text=summary,
    )


US_ONLY = "Supports community education programs for nonprofits in the United States."
NO_GEO = "Supports community education programs for nonprofits."
GLOBAL = "Supports community education programs for nonprofits internationally."
KENYA = "Supports community education programs for nonprofits in Kenya."


class WildcardDoesNotFilter(unittest.TestCase):
    """The regression this file exists for: the default selection used to drop
    any grant lacking the literal words 'global' or 'international'."""

    def test_us_only_grant_survives_the_default_selection(self):
        ranked = rank_opportunity(grant(US_ONLY), GOAL, ["Global / International"])
        self.assertGreater(ranked.total_score, 0.0)

    def test_grant_with_no_geographic_signal_survives(self):
        ranked = rank_opportunity(grant(NO_GEO), GOAL, ["Global / International"])
        self.assertGreater(ranked.total_score, 0.0)
        self.assertEqual(ranked.scoring_breakdown["location_alignment"], 5.0)

    def test_wildcard_still_rewards_global_language(self):
        ranked = rank_opportunity(grant(GLOBAL), GOAL, ["Global / International"])
        self.assertEqual(ranked.scoring_breakdown["location_alignment"], 7.0)

    def test_wildcard_matches_the_no_filter_case(self):
        """Selecting the wildcard should behave like selecting nothing."""
        with_wildcard = rank_opportunity(grant(US_ONLY), GOAL, ["Global / International"])
        without_filter = rank_opportunity(grant(US_ONLY), GOAL, [])
        self.assertEqual(with_wildcard.total_score, without_filter.total_score)


class SpecificCountriesDoFilter(unittest.TestCase):
    def test_matching_country_scores_full_marks(self):
        ranked = rank_opportunity(grant(KENYA), GOAL, ["Kenya"])
        self.assertEqual(ranked.scoring_breakdown["location_alignment"], 10.0)
        self.assertTrue(any("Kenya" in n for n in ranked.ranking_notes))

    def test_non_matching_country_is_dropped(self):
        ranked = rank_opportunity(grant(KENYA), GOAL, ["Iceland"])
        self.assertEqual(ranked.total_score, 0.0)

    def test_united_states_synonyms(self):
        for text in ("in the United States", "across the USA", "a national program"):
            with self.subTest(text=text):
                ranked = rank_opportunity(
                    grant(f"Supports community education {text}."), GOAL, ["United States"]
                )
                self.assertEqual(ranked.scoring_breakdown["location_alignment"], 10.0)


class WildcardCombinedWithSpecificCountries(unittest.TestCase):
    def test_gate_is_off_when_wildcard_is_also_selected(self):
        ranked = rank_opportunity(grant(US_ONLY), GOAL, ["Global / International", "Kenya"])
        self.assertGreater(ranked.total_score, 0.0)

    def test_specific_match_still_wins_the_score(self):
        ranked = rank_opportunity(grant(KENYA), GOAL, ["Global / International", "Kenya"])
        self.assertEqual(ranked.scoring_breakdown["location_alignment"], 10.0)
        self.assertTrue(any("Kenya" in n for n in ranked.ranking_notes))

    def test_best_of_several_countries_is_used_not_the_first(self):
        """The old loop broke on first match, so ordering could decide the score."""
        ranked = rank_opportunity(grant(KENYA), GOAL, ["Iceland", "Kenya"])
        self.assertEqual(ranked.scoring_breakdown["location_alignment"], 10.0)


if __name__ == "__main__":
    unittest.main()
