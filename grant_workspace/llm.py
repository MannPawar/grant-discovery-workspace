from __future__ import annotations

import os

from grant_workspace.config import LLM_PROVIDERS, OLLAMA_NUM_CTX


def call_llm(system_prompt: str, user_prompt: str, llm_config: dict) -> str:
    provider = llm_config.get("provider", "Ollama (Local)")
    raw_key = llm_config.get("api_key", "").strip()
    # Strip any invisible zero-width spaces or non-ASCII characters that crash HTTP headers
    api_key = "".join(c for c in raw_key if ord(c) < 128 and not c.isspace())

    # Fall back to the provider's configured default, not a hard-coded name
    # the setup instructions never install.
    default_model = LLM_PROVIDERS.get(provider, {}).get("default_model", "")
    model_name = (llm_config.get("model_name") or default_model).strip()
    # Optional temperature override — search/extraction wants 0, drafting wants higher.
    try:
        temperature = float(llm_config.get("temperature", 0.7))
    except (TypeError, ValueError):
        temperature = 0.7

    if provider == "Ollama (Local)":
        import requests

        # Determine the base URL, defaulting to local if empty
        ollama_base = llm_config.get("base_url", "http://127.0.0.1:11434").strip()
        if not ollama_base:
            ollama_base = "http://127.0.0.1:11434"
        # Native endpoint, so strip the /v1 suffix the OpenAI client wanted.
        ollama_base = ollama_base.rstrip("/")
        if ollama_base.endswith("/v1"):
            ollama_base = ollama_base[:-3].rstrip("/")

        # Ollama serves every model with a small default context window (4096)
        # regardless of what the model supports, and it does not warn. At that
        # size the extraction prompts leave almost nothing for the reply: a
        # reasoning model such as deepseek-r1 spends what is left on its <think>
        # block and never reaches the JSON, and the manual-mode prompt overruns
        # the window outright, returning
        #   "request (6520 tokens) exceeds the available context size (4096)".
        # Both present as the model being incapable, which it is not.
        #
        # This goes through Ollama's NATIVE /api/chat rather than its
        # OpenAI-compatible /v1 endpoint, because the compatibility layer
        # silently discards the options block: passing num_ctx through
        # extra_body was measured and left the served context at 4096.
        try:
            num_ctx = int(llm_config.get("num_ctx") or OLLAMA_NUM_CTX)
        except (TypeError, ValueError):
            num_ctx = OLLAMA_NUM_CTX

        payload = {
            "model": model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "options": {"num_ctx": num_ctx, "temperature": temperature},
        }

        # Optional control over a hybrid reasoning model's scratchpad. Left
        # unset by default, and callers should think twice before setting it:
        # measured on qwen3:4b via Ollama 0.30.8, think=False does not stop the
        # model reasoning, it stops Ollama separating the reasoning out, so the
        # prose lands in "content" with the JSON buried in it. Unset gives a
        # clean content field and a separate "thinking" field, which is what
        # every caller here actually wants.
        think = llm_config.get("think")
        if think is not None:
            payload["think"] = bool(think)

        try:
            response = requests.post(
                f"{ollama_base}/api/chat",
                json=payload,
                headers={"ngrok-skip-browser-warning": "69420"},
                timeout=600,
            )
            # Models without a thinking mode reject the flag outright. Retry once
            # without it rather than failing the whole source.
            if response.status_code != 200 and "think" in payload:
                payload.pop("think")
                response = requests.post(
                    f"{ollama_base}/api/chat",
                    json=payload,
                    headers={"ngrok-skip-browser-warning": "69420"},
                    timeout=600,
                )
            if response.status_code != 200:
                return f"Error: Ollama returned {response.status_code}: {response.text[:300]}"
            message = (response.json() or {}).get("message") or {}
            content = (message.get("content") or "").strip()
            if content:
                return content
            # Newer Ollama splits a reasoning model's scratchpad into its own
            # field. An empty content with a populated thinking field means the
            # model used the whole budget reasoning and never answered, which is
            # worth saying plainly rather than returning an empty string.
            if message.get("thinking"):
                return "Error: model produced only reasoning and no answer; raise OLLAMA_NUM_CTX."
            return ""
        except Exception as e:
            return f"Error: {str(e)}"

    elif provider == "OpenAI":
        if not api_key:
            return "Error: OpenAI API Key is missing."
        from openai import OpenAI
        client = OpenAI(api_key=api_key)
        try:
            response = client.chat.completions.create(
                model=model_name,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=temperature,
            )
            if isinstance(response, str):
                return response
            return response.choices[0].message.content
        except Exception as e:
            return f"Error: {str(e)}"

    elif provider == "Google Gemini":
        if not api_key:
            return "Error: Google Gemini API Key is missing."
        try:
            from google import genai
            client = genai.Client(api_key=api_key)
            prompt = f"System Instructions:\n{system_prompt}\n\nUser Request:\n{user_prompt}"
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config={"temperature": temperature},
            )
            return response.text
        except Exception as e:
            return f"Error: {e}"

    elif provider == "Anthropic Claude":
        if not api_key:
            return "Error: Anthropic API Key is missing."
        from anthropic import Anthropic
        client = Anthropic(api_key=api_key)
        response = client.messages.create(
            model=model_name,
            max_tokens=1500,
            temperature=temperature,
            system=system_prompt,
            messages=[
                {"role": "user", "content": user_prompt}
            ]
        )
        return response.content[0].text

    elif provider == "OpenRouter":
        if not api_key:
            return "Error: OpenRouter API Key is missing."
        from openai import OpenAI
        client = OpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=api_key,
        )
        try:
            response = client.chat.completions.create(
                model=model_name,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=temperature,
                # Optional details recommended by OpenRouter
                extra_headers={
                    "X-Title": "Grant Discovery Workspace"
                }
            )
            if isinstance(response, str):
                return response
            return response.choices[0].message.content
        except Exception as e:
            return f"Error: {e}"

    return "Error: Invalid LLM provider selected."
