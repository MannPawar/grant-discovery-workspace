import unittest

from grant_workspace.config import MINIMUM_PASSING_SCORE
from grant_workspace.models import GrantOpportunity
from grant_workspace.search import rank_opportunity


class RankingSmokeTest(unittest.TestCase):
    def test_nonprofit_community_grant_scores_above_threshold(self):
        opportunity = GrantOpportunity(
            title="Community Education and Access Grant",
            source_name="Test Source",
            source_url="https://example.com/grant",
            search_url="https://example.com/search",
            summary=(
                "Funds nonprofit programs supporting community education, youth training, "
                "and equitable access to essential services."
            ),
            deadline="Ongoing",
            funding_amount="$100,000",
            eligibility="501(c)(3) nonprofit organizations",
            raw_text="community education access equity nonprofit youth training outreach",
        )

        ranked = rank_opportunity(opportunity, "community education access")
        self.assertGreater(ranked.total_score, MINIMUM_PASSING_SCORE)

    def test_country_mismatch_is_filtered_out(self):
        opportunity = GrantOpportunity(
            title="Regional Education Fund",
            source_name="Test Source",
            source_url="https://example.com/grant",
            search_url="https://example.com/search",
            summary="Supports education programs in Iceland only.",
            eligibility="Nonprofits",
            raw_text="education iceland",
        )

        ranked = rank_opportunity(opportunity, "education access", countries=["Kenya"])
        self.assertEqual(ranked.total_score, 0.0)


if __name__ == "__main__":
    unittest.main()
