"""Applicant fit must follow the configured profile, not a built-in assumption.

The rubric previously hardcoded nonprofit language, so a university research
grant, an SBIR award, or an artist fellowship was scored 3.5 on applicant fit
while an otherwise identical nonprofit grant scored 8.0 or higher. That made the
tool nonprofit-only in substance regardless of how it was described.
"""
import unittest
from unittest import mock

from grant_workspace import search
from grant_workspace.config import ORG_PROFILE
from grant_workspace.models import GrantOpportunity

GOAL = "community education access"

PROFILES = {
    "nonprofit": ["nonprofit", "not-for-profit", "501(c)(3)", "NGO"],
    "academic": ["principal investigator", "university", "faculty", "research institution"],
    "small business": ["small business", "SBIR", "STTR", "for-profit"],
    "individual": ["individual artist", "fellowship", "independent scholar"],
}

OPPORTUNITY_TEXT = {
    "nonprofit": "Open to 501(c)(3) nonprofit organizations delivering community education.",
    "academic": "Open to a principal investigator at any accredited university or research institution.",
    "small business": "SBIR Phase I awards for a small business developing education technology.",
    "individual": "A fellowship for an individual artist working on community education projects.",
}


def opportunity(summary):
    return GrantOpportunity(
        title="Community Education Grant",
        source_name="Test",
        source_url="https://example.com/g",
        search_url="https://example.com/s",
        summary=summary,
        eligibility=summary,
        raw_text=summary,
    )


def score_with_profile(terms, summary):
    with mock.patch.dict(ORG_PROFILE, {"eligibility_terms": terms}):
        ranked = search.rank_opportunity(opportunity(summary), GOAL)
    return ranked.scoring_breakdown["applicant_fit"]


class ApplicantFitFollowsProfileTests(unittest.TestCase):
    def test_each_applicant_type_scores_well_on_its_own_opportunity(self):
        for kind, terms in PROFILES.items():
            with self.subTest(applicant=kind):
                score = score_with_profile(terms, OPPORTUNITY_TEXT[kind])
                self.assertGreaterEqual(
                    score, 8.0,
                    f"{kind} profile should recognise its own eligibility language")

    def test_mismatched_applicant_type_scores_low(self):
        """An SBIR award should not read as a strong fit for a nonprofit profile."""
        score = score_with_profile(PROFILES["nonprofit"], OPPORTUNITY_TEXT["small business"])
        self.assertEqual(score, 3.5)

    def test_corroborating_terms_raise_the_score(self):
        one = score_with_profile(["university"], OPPORTUNITY_TEXT["academic"])
        several = score_with_profile(
            ["university", "principal investigator", "research institution"],
            OPPORTUNITY_TEXT["academic"])
        self.assertGreater(several, one)
        self.assertLessEqual(several, 10.0)

    def test_no_applicant_type_falls_back_to_the_ineligible_floor(self):
        """Scores differ with how many eligibility terms a listing happens to
        contain, which is the corroboration rule working. What must not happen
        is any applicant type dropping to the 3.5 'not eligible' floor on its
        own opportunity, which is exactly what the old hardcoded rule did to
        everyone except nonprofits."""
        scores = {
            kind: score_with_profile(terms, OPPORTUNITY_TEXT[kind])
            for kind, terms in PROFILES.items()
        }
        floored = {k: v for k, v in scores.items() if v <= 3.5}
        self.assertEqual(floored, {}, f"applicant types scored as ineligible: {scores}")


class SourceQueryTests(unittest.TestCase):
    def test_applicant_type_is_substituted_into_source_queries(self):
        t = search.SourceTarget("Web Search", "https://example.com/s?q={q}+{a}+grant")
        url = t.render("education access", "small business")
        self.assertIn("small+business", url)
        self.assertNotIn("{a}", url)

    def test_templates_without_the_placeholder_are_unaffected(self):
        t = search.SourceTarget("Listing", "https://example.com/listing")
        self.assertEqual(t.render("anything", "any applicant"), "https://example.com/listing")


if __name__ == "__main__":
    unittest.main()
