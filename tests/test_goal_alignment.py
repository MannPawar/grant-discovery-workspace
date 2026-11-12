"""Goal alignment must measure the grant, not the page it was listed on.

Measured on a live sample of 20 extracted grants, 19 scored exactly 10/10 on
goal alignment, the highest-weighted factor, so it could not discriminate. Two
causes: every grant carried the same listing-page excerpt as evidence, and
function words such as "for" and "programs" counted as matches.
"""
import unittest

from grant_workspace.models import GrantOpportunity
from grant_workspace.search import rank_opportunity

GOAL = "after-school education programs for underserved youth"


def grant(title: str, summary: str = "", raw_text: str = "") -> GrantOpportunity:
    return GrantOpportunity(title=title, source_name="S", source_url="https://x/" + title,
                            search_url="https://x", summary=summary, raw_text=raw_text)


class GoalAlignmentTests(unittest.TestCase):
    def test_grants_from_one_page_are_scored_on_their_own_text(self):
        on_topic = rank_opportunity(grant("After School Education Grants for Youth"), GOAL, [])
        off_topic = rank_opportunity(grant("Rural Bridge Repair Fund"), GOAL, [])
        self.assertGreater(on_topic.scoring_breakdown["goal_alignment"],
                           off_topic.scoring_breakdown["goal_alignment"])

    def test_function_words_do_not_count(self):
        # Shares only "for" and "programs" with the goal.
        scored = rank_opportunity(grant("Programs for Coastal Fisheries"), GOAL, [])
        self.assertEqual(scored.scoring_breakdown["goal_alignment"], 0.0)

    def test_word_forms_match(self):
        scored = rank_opportunity(grant("Educational Access Equity Grants"), GOAL, [])
        self.assertGreater(scored.scoring_breakdown["goal_alignment"], 0.0)

    def test_score_is_share_of_goal_terms(self):
        # Goal content terms: after, school, education, youth. All four present.
        full = rank_opportunity(grant("After School Education for Youth"), GOAL, [])
        self.assertEqual(full.scoring_breakdown["goal_alignment"], 10.0)
        half = rank_opportunity(grant("Youth Education Fund"), GOAL, [])
        self.assertEqual(half.scoring_breakdown["goal_alignment"], 5.0)


if __name__ == "__main__":
    unittest.main()
