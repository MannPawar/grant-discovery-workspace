from __future__ import annotations

import os

def call_llm(system_prompt: str, user_prompt: str, llm_config: dict) -> str:
    provider = llm_config.get("provider", "Ollama (Local)")
    raw_key = llm_config.get("api_key", "").strip()
    # Strip any invisible zero-width spaces or non-ASCII characters that crash HTTP headers
    api_key = "".join(c for c in raw_key if ord(c) < 128 and not c.isspace())

    model_name = llm_config.get("model_name", "llama3").strip()
    # Optional temperature override — search/extraction wants 0, drafting wants higher.
    try:
        temperature = float(llm_config.get("temperature", 0.7))
    except (TypeError, ValueError):
        temperature = 0.7

    if provider == "Ollama (Local)":
        from openai import OpenAI
        
        # Determine the base URL, defaulting to local if empty
        ollama_base = llm_config.get("base_url", "http://127.0.0.1:11434").strip()
        if not ollama_base:
            ollama_base = "http://127.0.0.1:11434"
        
        # Ensure the URL ends with /v1 for the OpenAI-compatible endpoint
        if not ollama_base.endswith("/v1"):
            ollama_base = ollama_base.rstrip("/") + "/v1"
            
        client = OpenAI(
            base_url=ollama_base,
            api_key="ollama",  # Required by client but ignored by Ollama
            default_headers={"ngrok-skip-browser-warning": "69420"}
        )
        try:
            response = client.chat.completions.create(
                model=model_name,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=temperature,
            )
            # Handle both string and object responses (Ollama/OpenAI version differences)
            if isinstance(response, str):
                return response
            return response.choices[0].message.content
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
