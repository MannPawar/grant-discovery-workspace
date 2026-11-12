"""The fit-scoring weights live in config and are what ranking actually uses.

The paper states the weights "sit in a single configuration block, so that an
organization adapting the tool can tune relevance to its own priorities." Until
these tests existed they were literals inside rank_opportunity, so retuning them
meant editing ranking code.
"""
import unittest
from unittest import mock

from grant_workspace import config, search
from grant_workspace.models import GrantOpportunity


def a_grant() -> GrantOpportunity:
    return GrantOpportunity(
        title="Youth Education Grant",
        source_name="GrantWatch",
        source_url="https://example.org/g1",
        search_url="https://example.org",
        summary="Supports after-school education programs for underserved youth.",
        deadline="10/15/27",
        funding_amount="$25,000",
    )


class WeightConfigTests(unittest.TestCase):
    def test_weights_sum_to_one(self):
        self.assertAlmostEqual(sum(config.SCORING_WEIGHTS.values()), 1.0, places=6)

    def test_every_factor_in_the_breakdown_has_a_weight(self):
        scored = search.rank_opportunity(a_grant(), "after-school education", [])
        self.assertEqual(set(scored.scoring_breakdown), set(config.SCORING_WEIGHTS))

    def test_total_is_the_weighted_sum_of_the_breakdown(self):
        scored = search.rank_opportunity(a_grant(), "after-school education", [])
        expected = sum(
            scored.scoring_breakdown[k] * w for k, w in config.SCORING_WEIGHTS.items()
        )
        # breakdown values are rounded to 2dp before display
        self.assertAlmostEqual(scored.total_score, round(min(10.0, expected), 2), delta=0.02)

    def test_changing_the_config_changes_the_score(self):
        """Retuning is a config edit, not a code change."""
        baseline = search.rank_opportunity(a_grant(), "after-school education", []).total_score
        all_on_funding = {k: 0.0 for k in config.SCORING_WEIGHTS}
        all_on_funding["funding_level"] = 1.0
        with mock.patch.object(search, "SCORING_WEIGHTS", all_on_funding):
            retuned = search.rank_opportunity(a_grant(), "after-school education", [])
        self.assertAlmostEqual(retuned.total_score, retuned.scoring_breakdown["funding_level"], places=2)
        self.assertNotEqual(retuned.total_score, baseline)


if __name__ == "__main__":
    unittest.main()
