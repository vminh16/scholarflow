import json

import httpx
import pytest

from scholarflow.adapters.llm_openai import OpenAICompatTranslator
from scholarflow.adapters.sqlite_cache import MemoryCache
from scholarflow.core.glossary import Glossary
from scholarflow.core.models import Block, BlockKind, Status
from scholarflow.core.pipeline import TranslationService


@pytest.mark.parametrize("source, budget", [("Hi", 128), ("a" * 400, 364), ("a" * 2000, 1024)])
async def test_generation_budget_depends_on_source_not_context(source, budget):
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        data = {"choices": [{"delta": {"content": source}, "finish_reason": "stop"}]}
        return httpx.Response(200, text=f"data: {json.dumps(data)}\n\ndata: [DONE]\n\n")

    tr = OpenAICompatTranslator("http://model/v1", "test")
    await tr._client.aclose()
    tr._client = httpx.AsyncClient(
        base_url="http://model/v1", transport=httpx.MockTransport(respond)
    )
    try:
        svc = TranslationService(tr, MemoryCache(), Glossary([]), max_retries=0)
        block = Block("b", 0, 0, BlockKind.TEXT, (0, 0, 1, 1), source)
        previous = Block("p", 0, 0, BlockKind.TEXT, (0, 0, 1, 1), "Context " * 100)
        await svc.translate(block, previous, lambda *a: None, lambda *a: None)
        assert requests[0]["max_tokens"] == budget
    finally:
        await tr.aclose()


@pytest.mark.parametrize("recover", [False, True])
async def test_token_limit_retries_and_never_caches_truncated_text(recover):
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        reason = "stop" if recover and len(requests) == 2 else "length"
        data = {"choices": [{"delta": {"content": "Bản dịch."}, "finish_reason": reason}]}
        return httpx.Response(200, text=f"data: {json.dumps(data)}\n\ndata: [DONE]\n\n")

    tr = OpenAICompatTranslator("http://model/v1", "test")
    await tr._client.aclose()
    tr._client = httpx.AsyncClient(
        base_url="http://model/v1", transport=httpx.MockTransport(respond)
    )
    try:
        cache = MemoryCache()
        svc = TranslationService(tr, cache, Glossary([]), max_retries=1)
        block = Block("b", 0, 0, BlockKind.TEXT, (0, 0, 1, 1), "A sentence.")
        resets = []
        result = await svc.translate(block, None, lambda *a: None, resets.append)
        assert len(requests) == 2 and resets == ["b"]
        assert "token limit" in requests[1]["messages"][1]["content"]
        assert result.status is (Status.DONE if recover else Status.FLAGGED)
        assert len(cache) == (1 if recover else 0)
        if not recover:
            assert "token limit" in result.issues[0]
    finally:
        await tr.aclose()
