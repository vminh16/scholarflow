"""Translator adapter for any OpenAI-compatible chat endpoint.

Covers llama.cpp `llama-server` (CPU-only, the default), Ollama, vLLM, OpenAI, OpenRouter and
Gemini's OpenAI-compatible API.
"""

import json
from collections.abc import AsyncIterator

import httpx

from scholarflow.core.ports import TranslationTruncated


class OpenAICompatTranslator:
    def __init__(self, base_url: str, model: str, api_key: str = "", timeout: float = 120):
        self.name = f"openai-compat:{model}"
        self.model = model
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), headers=headers, timeout=timeout
        )

    async def stream(self, system: str, user: str, *, max_tokens: int = 1024) -> AsyncIterator[str]:
        body = {
            "model": self.model,
            "stream": True,
            "temperature": 0.1,
            "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        async with self._client.stream("POST", "/chat/completions", json=body) as resp:
            if resp.status_code >= 400:
                detail = (await resp.aread()).decode(errors="replace")[:300]
                raise RuntimeError(f"LLM endpoint returned {resp.status_code}: {detail}")
            async for line in resp.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    return
                choices = json.loads(data).get("choices") or []
                if choices and (chunk := (choices[0].get("delta") or {}).get("content")):
                    yield chunk
                if choices and choices[0].get("finish_reason") == "length":
                    raise TranslationTruncated(
                        "output reached token limit; translate fully and concisely"
                    )

    async def aclose(self) -> None:
        await self._client.aclose()
