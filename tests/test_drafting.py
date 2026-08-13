import unittest

from grant_workspace.corpus import COLLECTION_APPLICATIONS, COLLECTION_SUPPORTING
from grant_workspace.drafting import build_proposal_draft, parse_grant_prompt_sections
from grant_workspace.models import CorpusChunk, GrantOpportunity


class DraftingUpgradeTests(unittest.TestCase):
    def test_parse_grant_prompt_sections_splits_structured_prompt(self):
        grant = GrantOpportunity(
            title="Test Grant",
            source_name="Test",
            source_url="https://example.com/grant",
            search_url="https://example.com/search",
            summary="Please describe your mission. Please explain your impact.",
        )

        sections = parse_grant_prompt_sections(
            grant,
            prompt_text=(
                "1. Describe your mission and organizational background.\n"
                "2. Explain your implementation plan and partnerships.\n"
                "3. Provide measurable outcomes and evaluation methods."
            ),
        )

        self.assertGreaterEqual(len(sections), 3)
        self.assertEqual(sections[0]["question_type"], "mission")
        self.assertEqual(sections[2]["question_type"], "impact")

    def test_parse_grant_prompt_sections_keeps_header_bodies_together(self):
        grant = GrantOpportunity(
            title="Test Grant",
            source_name="Test",
            source_url="https://example.com/grant",
            search_url="https://example.com/search",
            summary="Application prompt",
        )

        sections = parse_grant_prompt_sections(
            grant,
            prompt_text=(
                "Organization Background:\n"
                "Describe your mission, history, and the communities you serve.\n\n"
                "Evaluation Plan:\n"
                "Explain how outcomes will be measured and reported."
            ),
        )

        self.assertEqual(len(sections), 2)
        self.assertIn("mission", sections[0]["question_type"])
        self.assertIn("impact", sections[1]["question_type"])

    def test_heading_blocks_are_not_absorbed_into_the_previous_section(self):
        """A block whose imperative verb sits on its second line must start a
        new section. Previously the anchors lacked re.MULTILINE, so such a
        block was silently merged into the preceding one."""
        grant = GrantOpportunity(
            title="Test Grant",
            source_name="Test",
            source_url="https://example.com/grant",
            search_url="https://example.com/search",
            summary="Application prompt",
        )

        sections = parse_grant_prompt_sections(
            grant,
            prompt_text=(
                "Organization Background:\n"
                "Describe your mission, history, and the communities you serve.\n\n"
                "Statement of Need:\n"
                "What problem does this program address?\n\n"
                "Evaluation Plan:\n"
                "Explain how outcomes will be measured and reported.\n\n"
                "Budget:\n"
                "How will the funds be used?"
            ),
        )

        self.assertEqual(len(sections), 4)
        self.assertEqual(
            [s["title"] for s in sections],
            ["Organization Background", "Statement of Need", "Evaluation Plan", "Budget"],
        )
        self.assertEqual(
            [s["question_type"] for s in sections],
            ["mission", "need", "impact", "budget"],
        )

    def test_single_word_heading_keeps_its_title(self):
        grant = GrantOpportunity(
            title="Test Grant",
            source_name="Test",
            source_url="https://example.com/grant",
            search_url="https://example.com/search",
            summary="Application prompt",
        )

        sections = parse_grant_prompt_sections(
            grant,
            prompt_text=(
                "Budget:\nHow will the funds be used?\n\n"
                "Timeline:\nWhen will each phase be delivered?"
            ),
        )

        self.assertEqual([s["title"] for s in sections], ["Budget", "Timeline"])

    def test_build_proposal_draft_returns_section_citations(self):
        grant = GrantOpportunity(
            title="Community Education Access Grant",
            source_name="Test",
            source_url="https://example.com/grant",
            search_url="https://example.com/search",
            summary="Please describe your organizational background and expected outcomes.",
        )
        corpus = [
            CorpusChunk(
                text="The organization expands education access through training, service delivery, and advocacy.",
                source_file="Example Foundation Application 2025.pdf",
                collection_name=COLLECTION_APPLICATIONS,
                priority=1.15,
                section_title="Organizational Background",
                page_start=1,
                page_end=2,
            ),
            CorpusChunk(
                text="Since 2020 the organization has served tens of thousands of families across the United States.",
                source_file="Example Impact Data 2025.pdf",
                collection_name=COLLECTION_SUPPORTING,
                priority=1.0,
                section_title="Impact Data",
                page_start=2,
                page_end=3,
            ),
        ]

        draft = build_proposal_draft(
            grant,
            "community education access",
            corpus_chunks=corpus,
            prompt_text=(
                "Describe your organizational background.\n"
                "Provide measurable outcomes."
            ),
        )

        self.assertTrue(draft.sections)
        self.assertGreaterEqual(len(draft.sections), 2)
        self.assertTrue(draft.source_citations)
        self.assertIn("Example Foundation Application 2025.pdf", " ".join(draft.source_citations))
        self.assertTrue(draft.combined_longform_draft)
        self.assertTrue(draft.sections[0].longform_response)


if __name__ == "__main__":
    unittest.main()
