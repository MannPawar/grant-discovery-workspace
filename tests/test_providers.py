"""Every provider the interface offers must actually be reachable.

The SDK for each provider is imported lazily inside call_llm, so a missing
package or a renamed SDK method stays invisible until a user picks that
provider and clicks generate. These tests move that failure to CI. They make no
network calls: clients are built with dummy keys and only the attribute chain
the code relies on is checked.
"""
import importlib
import unittest

from grant_workspace.config import LLM_PROVIDERS
from grant_workspace.llm import call_llm


class ProviderRegistryTests(unittest.TestCase):
    def test_every_provider_is_handled_by_call_llm(self):
        """A provider in the picker that call_llm does not know would return
        'Invalid LLM provider' at click time."""
        for provider in LLM_PROVIDERS:
            with self.subTest(provider=provider):
                result = call_llm("sys", "user", {"provider": provider, "api_key": "", "model_name": "m"})
                self.assertNotIn("Invalid LLM provider", result)

    def test_unknown_provider_is_reported(self):
        result = call_llm("sys", "user", {"provider": "Nonexistent", "api_key": "k", "model_name": "m"})
        self.assertIn("Invalid LLM provider", result)

    def test_providers_needing_a_key_fail_closed_without_one(self):
        """No key must produce a clear error, never a silent empty draft."""
        for provider, spec in LLM_PROVIDERS.items():
            if not spec["needs_api_key"]:
                continue
            with self.subTest(provider=provider):
                result = call_llm("sys", "user", {"provider": provider, "api_key": "", "model_name": "m"})
                self.assertTrue(result.startswith("Error"), f"{provider} returned {result[:60]!r}")
                self.assertIn("API Key", result)

    def test_every_provider_declares_a_default_model(self):
        for provider, spec in LLM_PROVIDERS.items():
            with self.subTest(provider=provider):
                self.assertTrue(spec["default_model"].strip())


class SdkAvailabilityTests(unittest.TestCase):
    def test_every_provider_sdk_is_installed(self):
        """Catches the case where requirements.txt names a package that was
        never actually installed in the running environment."""
        missing = []
        for provider, spec in LLM_PROVIDERS.items():
            try:
                importlib.import_module(spec["module"])
            except ImportError:
                missing.append(f"{provider} needs {spec['module']}")
        self.assertEqual(missing, [], f"uninstalled provider SDKs: {missing}")

    def test_sdk_call_surfaces_still_exist(self):
        """Pins the exact attribute chains llm.py calls, so a breaking SDK
        major version fails here instead of mid-demo."""
        from openai import OpenAI
        client = OpenAI(api_key="dummy", base_url="http://localhost:1/v1")
        self.assertTrue(callable(client.chat.completions.create))

        from anthropic import Anthropic
        self.assertTrue(callable(Anthropic(api_key="dummy").messages.create))

        from google import genai
        self.assertTrue(callable(genai.Client(api_key="dummy").models.generate_content))


if __name__ == "__main__":
    unittest.main()
