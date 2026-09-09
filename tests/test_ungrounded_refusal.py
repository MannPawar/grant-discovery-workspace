"""Drafting must refuse when there is nothing to draft from.

This is not a hypothetical. Run against an empty corpus, the drafter produced a
submission-ready application containing invented outcome percentages, a named
programme and reserve fund that do not exist, and a citation to a 2023 impact
report that was never written. Every "Sources:" heading in that draft was empty,
because there were no sources.

A fabricated deadline wastes an afternoon. A fabricated outcome statistic sent to
a funder under the organization's name is misconduct, so drafting refuses rather
than guessing.
"""
import unittest
from unittest import mock

from grant_workspace.drafting import UngroundedDraftError, build_proposal_draft
from grant_workspace.models import CorpusChunk, GrantOpportunity


def a_grant() -> GrantOpportunity:
    return GrantOpportunity(
        title="Youth Education Grant",
        source_name="GrantWatch",
        source_url="https://example.org/g1",
        search_url="https://example.org",
        summary="Supports after-school education programmes.",
        deadline="10/15/26",
        funding_amount="$1,000",
    )


def a_chunk(text: str = "We served 1,240 youth in 2024 across two states.") -> CorpusChunk:
    return CorpusChunk(
        text=text,
        source_file="past_application_2024.pdf",
        collection_name="applications",
        # Past applications outrank supporting material in retrieval.
        priority=1.15,
        section_title="Impact",
        page_start=3,
        page_end=4,
    )


class RefusalTests(unittest.TestCase):
    def test_explicit_empty_corpus_is_refused(self):
        with self.assertRaises(UngroundedDraftError):
            build_proposal_draft(a_grant(), "after-school education", corpus_chunks=[])

    def test_empty_corpus_folder_is_refused(self):
        # corpus_chunks=None means "read the corpus folder"; an empty folder must
        # refuse rather than silently zero-shot.
        with mock.patch("grant_workspace.drafting.load_corpus", return_value=[]):
            with self.assertRaises(UngroundedDraftError):
                build_proposal_draft(a_grant(), "after-school education")

    def test_refusal_names_the_remedy(self):
        with self.assertRaises(UngroundedDraftError) as ctx:
            build_proposal_draft(a_grant(), "goal", corpus_chunks=[])
        message = str(ctx.exception).lower()
        self.assertIn("corpus/applications", message)
        self.assertIn("corpus/supporting", message)

    def test_refusal_happens_before_any_model_call(self):
        """The guard must run before spending tokens, and before a model gets a
        chance to invent evidence."""
        with mock.patch("grant_workspace.llm.call_llm") as called:
            with self.assertRaises(UngroundedDraftError):
                build_proposal_draft(a_grant(), "goal", corpus_chunks=[])
            called.assert_not_called()


class NonEmptyCorpusStillWorksTests(unittest.TestCase):
    def test_one_chunk_is_enough_to_proceed(self):
        """A populated corpus must NOT be refused. Guards that block real use
        get removed, so this pins the boundary at 'any documents at all'."""
        with mock.patch("grant_workspace.llm.call_llm", return_value="Drafted text."):
            try:
                draft = build_proposal_draft(
                    a_grant(), "after-school education", corpus_chunks=[a_chunk()]
                )
            except UngroundedDraftError:
                self.fail("refused a corpus that had documents in it")
        self.assertIsNotNone(draft)

    def test_folder_corpus_with_documents_proceeds(self):
        with mock.patch("grant_workspace.drafting.load_corpus", return_value=[a_chunk()]):
            with mock.patch("grant_workspace.llm.call_llm", return_value="Drafted text."):
                draft = build_proposal_draft(a_grant(), "goal")
        self.assertIsNotNone(draft)


if __name__ == "__main__":
    unittest.main()
