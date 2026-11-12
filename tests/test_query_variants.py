"""Natural-language funding goals become short keyword queries.

Grant portal search boxes generally require every word to match. Measured on
Simpler.Grants.gov: the goal "after-school education programs for underserved
youth" returned 0 results; "education youth" returned 46.
"""
import unittest
from unittest import mock

from grant_workspace import search
from grant_workspace.search import SearchContext, SourceTarget, _merge_cleaned, search_query_variants


class QueryVariantTests(unittest.TestCase):
    def test_sentence_becomes_adjacent_content_pairs(self):
        self.assertEqual(
            search_query_variants("after-school education programs for underserved youth"),
            ["after-school education", "education youth"],
        )

    def test_filler_and_stopwords_are_dropped(self):
        self.assertEqual(
            search_query_variants("community health clinics in rural areas"),
            ["community health", "health clinics", "clinics rural"],
        )

    def test_variants_are_capped(self):
        self.assertEqual(len(search_query_variants("clean water access and climate resilience adaptation")), 3)

    def test_single_content_word(self):
        self.assertEqual(search_query_variants("grants for literacy"), ["literacy"])

    def test_nothing_usable_falls_back_to_the_goal(self):
        self.assertEqual(search_query_variants("grants for programs"), ["grants for programs"])


class MergeTests(unittest.TestCase):
    def page(self, hrefs, text="t"):
        return {"links": [{"href": h, "text": h} for h in hrefs], "text": text,
                "money_hints": [], "date_hints": [], "base_host": "x"}

    def test_links_interleave_and_dedupe(self):
        merged = _merge_cleaned([self.page(["a", "b", "c"]), self.page(["b", "d"])])
        self.assertEqual([l["href"] for l in merged["links"]], ["a", "b", "d", "c"])


class FetchTests(unittest.TestCase):
    def test_query_responsive_source_fetches_each_variant(self):
        target = SourceTarget("Portal", "https://p.example/search?q={q}")
        session = mock.Mock()
        session.get.return_value = mock.Mock(text="<html><body>empty</body></html>",
                                             raise_for_status=lambda: None)
        ctx = SearchContext(session=session, funding_goal="after-school education programs for underserved youth",
                            countries=[], llm_config={})
        with mock.patch.object(search, "_agent_extract_grants_manual", return_value=([], "")):
            search._search_one_source(target, ctx)
        urls = [c.args[0] for c in session.get.call_args_list]
        self.assertEqual(urls, ["https://p.example/search?q=after-school+education",
                                "https://p.example/search?q=education+youth"])

    def test_standing_listing_is_fetched_once(self):
        target = SourceTarget("Listing", "https://p.example/grants")
        session = mock.Mock()
        session.get.return_value = mock.Mock(text="<html><body>empty</body></html>",
                                             raise_for_status=lambda: None)
        ctx = SearchContext(session=session, funding_goal="anything at all here", countries=[], llm_config={})
        with mock.patch.object(search, "_agent_extract_grants_manual", return_value=([], "")):
            search._search_one_source(target, ctx)
        self.assertEqual(session.get.call_count, 1)


if __name__ == "__main__":
    unittest.main()
