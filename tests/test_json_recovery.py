"""Recovering strict JSON from what models actually return.

Reasoning models such as deepseek-r1 prepend a <think> block. Those blocks
contain braces often enough that a naive "first brace to last brace" scan starts
inside the reasoning and never parses, which surfaces as "model returned no
parseable JSON" for every source. Model agnosticism is a stated feature, so
these have to survive.
"""
import unittest

from grant_workspace.search import _force_json

PAYLOAD = '{"grants": [{"title": "Youth Education Grant", "confidence": 0.9}]}'


class ThinkBlockTests(unittest.TestCase):
    def test_plain_json_still_parses(self):
        self.assertEqual(_force_json(PAYLOAD)["grants"][0]["title"], "Youth Education Grant")

    def test_think_block_is_stripped(self):
        raw = f"<think>Let me look at the links.</think>\n{PAYLOAD}"
        self.assertEqual(_force_json(raw)["grants"][0]["title"], "Youth Education Grant")

    def test_think_block_containing_braces_is_stripped(self):
        # The failure this guards: a brace inside the reasoning became the scan's
        # starting point and nothing downstream could parse.
        raw = (
            "<think>I could return {\"title\": \"maybe\"} but the schema wants "
            "an envelope like {grants: [...]}. Let me reconsider.</think>\n"
            + PAYLOAD
        )
        parsed = _force_json(raw)
        self.assertIsInstance(parsed, dict)
        self.assertEqual(parsed["grants"][0]["title"], "Youth Education Grant")

    def test_multiline_think_block(self):
        raw = "<think>\nline one\nline two {nested}\n</think>\n\n" + PAYLOAD
        self.assertEqual(_force_json(raw)["grants"][0]["title"], "Youth Education Grant")

    def test_thinking_tag_variant(self):
        raw = f"<thinking>reasoning here</thinking>{PAYLOAD}"
        self.assertEqual(_force_json(raw)["grants"][0]["title"], "Youth Education Grant")

    def test_unclosed_opening_tag_keeps_text_after_close(self):
        raw = f"stray preamble </think> {PAYLOAD}"
        self.assertEqual(_force_json(raw)["grants"][0]["title"], "Youth Education Grant")

    def test_think_block_with_fenced_json_after(self):
        raw = f"<think>weighing options</think>\n```json\n{PAYLOAD}\n```"
        self.assertEqual(_force_json(raw)["grants"][0]["title"], "Youth Education Grant")


class EnvelopePreferenceTests(unittest.TestCase):
    def test_object_is_preferred_over_inner_array(self):
        # Starting at the first "[" would return the inner list and fail the
        # caller's isinstance(parsed, dict) check.
        raw = "Here is the result: " + PAYLOAD
        parsed = _force_json(raw)
        self.assertIsInstance(parsed, dict)
        self.assertIn("grants", parsed)

    def test_prose_with_stray_brace_before_json(self):
        raw = "I considered {this} and then produced: " + PAYLOAD
        parsed = _force_json(raw)
        self.assertIsInstance(parsed, dict)
        self.assertEqual(len(parsed["grants"]), 1)

    def test_bare_array_still_parses(self):
        self.assertEqual(_force_json('[{"title": "x"}]'), [{"title": "x"}])


class DegenerateInputTests(unittest.TestCase):
    def test_empty_and_none(self):
        self.assertIsNone(_force_json(""))
        self.assertIsNone(_force_json(None))

    def test_pure_prose_returns_none(self):
        self.assertIsNone(_force_json("I could not find any grants on this page."))

    def test_think_block_with_no_json_after(self):
        self.assertIsNone(_force_json("<think>nothing here {maybe}</think>"))


if __name__ == "__main__":
    unittest.main()
