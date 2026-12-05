"""TranslationService and ReadingScheduler with scripted translators (no model, no network)."""

import asyncio

import pytest

from scholarflow.adapters.llm_fake import FakeTranslator
from scholarflow.adapters.sqlite_cache import MemoryCache
from scholarflow.core.events import EventBus
from scholarflow.core.glossary import Glossary, Term
from scholarflow.core.models import Block, BlockKind, Book, Status
from scholarflow.core.pipeline import TranslationService, build_user_prompt
from scholarflow.core.scheduler import ReadingScheduler

SRC = "The derivative of <m1/> is computed once per node of the graph."


def block(i: int, page: int = 0, text: str = SRC, kind=BlockKind.TEXT) -> Block:
    return Block(f"b{i}", i, page, kind, (0, 0, 1, 1), text)


class Scripted:
    """Returns the scripted outputs in order and records every user prompt."""

    name = "scripted"

    def __init__(self, *outputs: str):
        self.outputs = list(outputs)
        self.prompts: list[str] = []

    async def stream(self, system: str, user: str, *, max_tokens: int = 1024):
        self.prompts.append(user)
        for word in self.outputs.pop(0).split(" "):
            yield word + " "


class Echo:
    """Translates every block instantly; optionally waits on a gate first."""

    name = "echo"

    def __init__(self, gate: asyncio.Event | None = None):
        self.gate = gate
        self.seen: list[str] = []

    async def stream(self, system: str, user: str, *, max_tokens: int = 1024):
        text = user.rsplit("Translate:\n", 1)[-1]
        self.seen.append(text)
        if self.gate:
            await self.gate.wait()
        yield f"VI {text}"


async def test_failed_check_is_retried_with_feedback_then_cached():
    tr = Scripted(
        "Đạo hàm được tính một lần cho mỗi nút của đồ thị.",
        "Đạo hàm của <m1/> được tính một lần cho mỗi nút.",
    )
    svc = TranslationService(tr, MemoryCache(), Glossary([]))
    resets = []
    result = await svc.translate(block(0), None, on_delta=lambda *a: None, on_reset=resets.append)
    assert (
        result.status is Status.DONE
        and result.text == "Đạo hàm của <m1/> được tính một lần cho mỗi nút."
    )
    assert resets == ["b0"]
    assert "missing <m1/>" in tr.prompts[1]
    again = await svc.translate(block(0), None, on_delta=lambda *a: None, on_reset=lambda *a: None)
    assert again.text == result.text and len(tr.prompts) == 2  # served from cache


async def test_persistent_failure_is_flagged_and_not_cached():
    tr = Scripted(*["Không có thẻ nào ở đây cả, bản dịch bị thiếu công thức."] * 3)
    cache = MemoryCache()
    svc = TranslationService(tr, cache, Glossary([]), max_retries=2)
    result = await svc.translate(block(0), None, on_delta=lambda *a: None, on_reset=lambda *a: None)
    assert result.status is Status.FLAGGED and result.issues == ["missing <m1/>"]
    assert len(tr.prompts) == 3 and not cache


def test_context_paragraph_is_marked_as_not_to_translate_and_comes_before_the_text():
    prompt = build_user_prompt(block(1, text="Second."), block(0, text="First."), [], [])
    assert "(context only, do not translate):\nFirst." in prompt
    assert prompt.endswith("Translate:\nSecond.")


async def run_until_idle(sched: ReadingScheduler):
    for _ in range(200):
        await asyncio.sleep(0)
        if not sched.running and sched.next_index() is None:
            return
    raise AssertionError("scheduler did not go idle")


async def test_scheduler_translates_around_the_reader_ahead_first_and_skips_far_pages():
    blocks = [block(i, page=i, text=f"b{i} has its own text <m1/>.") for i in range(8)]
    blocks.insert(3, block(99, page=2, kind=BlockKind.DISPLAY_MATH, text=""))
    for i, b in enumerate(blocks):
        b.index = i
    tr = Echo()
    sched = ReadingScheduler(
        Book("x", "t", 8, blocks), TranslationService(tr, MemoryCache(), Glossary([])), EventBus()
    )
    sched.set_focus(4)  # block b3 on page 3; window = pages 2..5
    sched.start()
    await run_until_idle(sched)
    await sched.stop()
    assert [s.split()[0] for s in tr.seen] == ["b3", "b4", "b5", "b2"]  # ahead first, then back
    assert sorted(sched.results) == ["b2", "b3", "b4", "b5"]  # display math never translated


async def test_visible_range_can_extend_past_the_old_window_and_prefetches_after_it():
    tr = Stuck("never")
    sched = ReadingScheduler(
        pages_book(12), TranslationService(tr, MemoryCache(), Glossary([])), EventBus()
    )
    sched.set_focus(2, last=6)
    sched.set_ahead(10, 11)
    sched.start()
    await run_until_idle(sched)
    await sched.stop()
    assert tr.seen == ["b2", "b3", "b4", "b5", "b6", "b7", "b1", "b10", "b11"]


def test_empty_viewport_releases_the_previous_range_for_chapter_work():
    tr = Stuck("never")
    sched = ReadingScheduler(
        pages_book(12), TranslationService(tr, MemoryCache(), Glossary([])), EventBus()
    )
    sched.set_focus(2, last=6)
    sched.set_ahead(10, 11)
    sched.set_focus(None)
    assert sched.next_index() == 10


async def test_glossary_edit_while_a_block_is_running_keeps_the_new_translation():
    gate = asyncio.Event()
    tr = Echo(gate)
    cache = MemoryCache()
    svc = TranslationService(tr, cache, Glossary([]))
    bus = EventBus()
    events = []

    async def listen():
        async for e in bus.subscribe():
            events.append(e)

    listener = asyncio.create_task(listen())
    b = block(0, text="A computational graph has nodes.")
    sched = ReadingScheduler(Book("x", "t", 1, [b]), svc, bus)
    sched.start()
    await asyncio.sleep(0)
    assert sched.running == {"b0"}
    # user edits the glossary; the new translation is already cached (e.g. from another book)
    svc.glossary = Glossary([Term("computational graph", "đồ thị tính toán")])
    cache.put(svc.cache_key(b, None), "Đồ thị tính toán có các nút.")
    sched.requeue([0])
    gate.set()  # the stale run finishes after the edit
    await run_until_idle(sched)
    await asyncio.sleep(0)
    await sched.stop()
    listener.cancel()
    assert sched.results["b0"].text == "Đồ thị tính toán có các nút."
    done = [e for e in events if e["type"] == "done"]
    assert done[-1]["text"] == "Đồ thị tính toán có các nút."


async def test_requeue_of_a_running_block_without_cache_goes_back_to_pending():
    gate = asyncio.Event()
    tr = Echo(gate)
    svc = TranslationService(tr, MemoryCache(), Glossary([]))
    bus = EventBus()
    events = []
    sub = bus.subscribe()

    async def listen():
        async for e in sub:
            events.append(e)

    listener = asyncio.create_task(listen())
    b = block(0, text="A computational graph has nodes.")
    sched = ReadingScheduler(Book("x", "t", 1, [b]), svc, bus)
    sched.start()
    while not tr.seen:  # the run is streaming, blocked on the gate
        await asyncio.sleep(0)
    sched.requeue([0])  # e.g. its glossary terms changed
    gate.set()
    await run_until_idle(sched)
    await asyncio.sleep(0)
    await sched.stop()
    listener.cancel()
    statuses = [e["status"] for e in events if e["type"] == "status"]
    assert statuses == ["running", "pending", "running"]
    assert len(tr.seen) == 2  # the stale run was cancelled, not finished
    assert sched.results["b0"].status is Status.DONE
    assert not any(e["type"] == "done" and e["status"] != "done" for e in events)


async def test_failed_block_is_retried_later(monkeypatch):
    import scholarflow.core.scheduler as scheduler_module

    monkeypatch.setattr(scheduler_module, "RETRY_AFTER_S", 0)

    class DownThenUp:
        name = "flaky"
        calls = 0

        async def stream(self, system, user, *, max_tokens=1024):
            DownThenUp.calls += 1
            if DownThenUp.calls == 1:
                raise RuntimeError("LLM endpoint returned 503: loading model")
            yield "Đạo hàm của <m1/> được tính một lần cho mỗi nút của đồ thị."

    sched = ReadingScheduler(
        Book("x", "t", 1, [block(0)]),
        TranslationService(DownThenUp(), MemoryCache(), Glossary([])),
        EventBus(),
    )
    sched.start()
    for _ in range(200):
        await asyncio.sleep(0)
        if sched.results.get("b0") and sched.results["b0"].status is Status.DONE:
            break
    await sched.stop()
    assert sched.results["b0"].status is Status.DONE and DownThenUp.calls == 2


async def test_fake_translator_handles_ies_and_es_plurals_without_qa_flag():
    from scholarflow.adapters.llm_fake import FakeTranslator

    glossary = Glossary([Term("query", "truy vấn"), Term("branch", "nhánh")])
    b = block(0, text="Queries and branches differ.")
    svc = TranslationService(FakeTranslator(delay=0), MemoryCache(), glossary)
    res = await svc.translate(b, None, on_delta=lambda *a: None, on_reset=lambda *a: None)
    assert res.status is Status.DONE
    assert "truy vấn" in res.text and "nhánh" in res.text


def test_extract_context_sentence_trims_to_last_sentence():
    from scholarflow.core.pipeline import extract_context_sentence

    long_text = (
        "First sentence about optimization. Second sentence with details. Final sentence here."
    )
    ctx = extract_context_sentence(long_text, max_chars=200)
    assert ctx == "Final sentence here."


def test_extract_context_sentence_handles_abbreviations_and_caps():
    from scholarflow.core.pipeline import extract_context_sentence

    text = "We refer to Fig. 1.2 for illustration. The gradient vanishes rapidly."
    assert extract_context_sentence(text, max_chars=200) == "The gradient vanishes rapidly."


def test_extract_context_sentence_trims_cleanly_at_word_boundary():
    from scholarflow.core.pipeline import extract_context_sentence

    long_sentence = "This is a sentence containing several words that exceed the character limit."
    ctx = extract_context_sentence(long_sentence, max_chars=35)
    assert len(ctx) <= 35
    assert ctx == "that exceed the character limit."


def test_heading_blocks_omit_previous_context_in_prompt_and_cache_key():
    prev = block(0, text="Some previous paragraph context.")
    heading = block(1, text="2.1 Architecture", kind=BlockKind.HEADING)
    prompt = build_user_prompt(heading, prev, [], [])
    assert "(context only" not in prompt

    svc = TranslationService(Scripted("2.1 Kiến trúc"), MemoryCache(), Glossary([]))
    key_with_prev = svc.cache_key(heading, prev)
    key_without_prev = svc.cache_key(heading, None)
    assert key_with_prev == key_without_prev


async def test_soft_glossary_failure_retries_at_most_once_and_is_cached():
    # Only soft failure (glossary mismatch), no hard tag problems
    tr = Scripted(
        "Bản dịch lần một dùng độ lệch.",
        "Bản dịch lần hai vẫn dùng độ lệch.",
    )
    cache = MemoryCache()
    terms = [Term("bias", "độ chệch")]
    svc = TranslationService(tr, cache, Glossary(terms), max_retries=2)
    b = block(0, text="The model bias is small.")
    result = await svc.translate(b, None, on_delta=lambda *a: None, on_reset=lambda *a: None)
    assert result.status is Status.FLAGGED
    assert any("bias" in iss for iss in result.issues)
    assert len(tr.prompts) == 2  # retried only once for soft errors, not twice!
    # Cache MUST contain the translation so reopen doesn't burn CPU
    assert len(cache) == 1

    # Reload from cache yields FLAGGED with issues immediately without LLM calls
    cached_hit = svc.cached(b, None)
    assert cached_hit is not None
    assert cached_hit.status is Status.FLAGGED
    assert cached_hit.text == "Bản dịch lần hai vẫn dùng độ lệch."


class Stuck:
    """Blocks whose text starts with `stuck` never finish (a long paragraph); others are instant."""

    name = "stuck"

    def __init__(self, stuck: str):
        self.stuck = stuck
        self.seen: list[str] = []

    async def stream(self, system: str, user: str, *, max_tokens: int = 1024):
        text = user.rsplit("Translate:\n", 1)[-1]
        self.seen.append(text.split()[0])
        if text.startswith(self.stuck):
            await asyncio.Event().wait()
        yield f"VI {text}"


def pages_book(n: int) -> Book:
    return Book(
        "x", "t", n, [block(i, page=i, text=f"b{i} has its own text <m1/>.") for i in range(n)]
    )


async def wait_for(cond, steps: int = 500):
    for _ in range(steps):
        if cond():
            return
        await asyncio.sleep(0)
    raise AssertionError("condition not reached")


async def test_jumping_far_cancels_the_running_block_and_translates_the_new_page_first():
    tr = Stuck("b0")
    bus = EventBus()
    events = []

    async def listen():
        async for e in bus.subscribe():
            events.append(e)

    listener = asyncio.create_task(listen())
    await asyncio.sleep(0)
    sched = ReadingScheduler(
        pages_book(10), TranslationService(tr, MemoryCache(), Glossary([])), bus
    )
    sched.start()
    await wait_for(lambda: tr.seen == ["b0"])  # b0 is streaming
    sched.set_focus(4, last=5)  # the reader scrolls past this range too
    sched.set_focus(7, last=8)
    await wait_for(lambda: "b8" in sched.results)
    await sched.stop()
    assert tr.seen[:3] == ["b0", "b7", "b8"]
    assert "b4" not in tr.seen and "b5" not in tr.seen
    assert "b0" not in sched.results and 0 in sched.pending  # back in the queue for later
    listener.cancel()
    assert {
        "type": "status",
        "id": "b0",
        "status": "pending",
    } in events  # the reader drops the partial text


async def test_moving_within_the_window_keeps_the_running_block():
    tr = Stuck("b0")
    sched = ReadingScheduler(
        pages_book(10), TranslationService(tr, MemoryCache(), Glossary([])), EventBus()
    )
    sched.start()
    await wait_for(lambda: tr.seen == ["b0"])  # b0 is streaming
    sched.set_focus(1)  # next page: page 0 is still in the window 0..3
    for _ in range(50):
        await asyncio.sleep(0)
    await sched.stop()
    assert "b0" in tr.seen and tr.seen.count("b0") == 1
    assert 0 not in sched.pending  # never cancelled


@pytest.mark.parametrize("target", [2, 8])
async def test_hover_pin_does_not_cancel_running_block(target):
    tr = Echo(asyncio.Event())
    sched = ReadingScheduler(
        pages_book(10), TranslationService(tr, MemoryCache(), Glossary([])), EventBus()
    )
    sched.start()
    try:
        await wait_for(lambda: len(tr.seen) == 1)
        sched.set_focus(target, pin=True)
        for _ in range(20):
            await asyncio.sleep(0)
        assert len(tr.seen) == 1
        assert 0 not in sched.pending
        tr.gate.set()
        await wait_for(lambda: f"b{target}" in sched.results)
        assert tr.seen[1].startswith(f"b{target}")
    finally:
        await sched.stop()


async def test_translate_ahead_fills_the_chapter_once_the_reading_window_is_done():
    tr = Stuck("never")
    sched = ReadingScheduler(
        pages_book(10), TranslationService(tr, MemoryCache(), Glossary([])), EventBus()
    )
    sched.set_ahead(0, 9)  # "translate this chapter ahead"
    sched.start()
    await wait_for(lambda: len(sched.results) == 10)
    await sched.stop()
    assert tr.seen[:3] == ["b0", "b1", "b2"]  # the reading window (pages 0..2) first, then in order


async def test_ahead_work_yields_only_when_the_reader_needs_the_cpu():
    tr = Stuck("b6")
    sched = ReadingScheduler(
        pages_book(10), TranslationService(tr, MemoryCache(), Glossary([])), EventBus()
    )
    sched.set_ahead(0, 9)
    sched.start()
    await wait_for(lambda: tr.seen[-1:] == ["b6"])  # ahead, far from page 0
    sched.set_focus(1)  # window 0..3 is all done: nothing for the reader to wait for
    for _ in range(50):
        await asyncio.sleep(0)
    assert tr.seen.count("b6") == 1 and 6 not in sched.pending  # kept running
    sched.set_ahead(None, None)
    sched.set_focus(8)  # window 7..9 has work: the ahead run yields
    await wait_for(lambda: "b8" in sched.results)
    await sched.stop()
    assert 6 in sched.pending


async def test_focus_jump_frees_single_slot_and_cancelled_paragraph_is_retried():
    class Slow:
        name = "slow"
        paragraph_s = 0.2

        def __init__(self):
            self.started = asyncio.Queue()
            self.active = self.peak = 0
            self.cancelled = []

        async def stream(self, system, user, *, max_tokens=1024):
            text = user.rsplit("Translate:\n", 1)[-1]
            self.active += 1
            self.peak = max(self.peak, self.active)
            try:
                self.started.put_nowait(text.split()[0])
                yield "VI "  # partial output must never become a cache hit
                await asyncio.sleep(self.paragraph_s)
                yield text
            except asyncio.CancelledError:
                self.cancelled.append(text.split()[0])
                raise
            finally:
                self.active -= 1

    tr = Slow()
    cache = MemoryCache()
    svc = TranslationService(tr, cache, Glossary([]))
    sched = ReadingScheduler(pages_book(12), svc, EventBus())  # default: one llama slot
    sched.start()
    try:
        assert await asyncio.wait_for(tr.started.get(), 1) == "b0"
        # Allow every configured worker to enter its translator, if concurrency is permitted.
        for _ in range(20):
            await asyncio.sleep(0)
        jumped_at = asyncio.get_running_loop().time()
        sched.set_focus(8, last=9)
        assert await asyncio.wait_for(tr.started.get(), tr.paragraph_s) == "b8"
        delay = asyncio.get_running_loop().time() - jumped_at
        print(
            f"focus-to-visible start: {delay:.4f}s; paragraph: {tr.paragraph_s}s; peak: {tr.peak}"
        )
        assert delay < tr.paragraph_s
        assert tr.peak == 1
        assert tr.cancelled == ["b0"]
        assert 0 in sched.pending and "b0" not in sched.results
        assert svc.cached(sched.book.blocks[0], None) is None
        sched.set_focus(0)
        assert await asyncio.wait_for(tr.started.get(), tr.paragraph_s) == "b0"
        await asyncio.wait_for(wait_for_result(sched, "b0"), 1)
        assert svc.cached(sched.book.blocks[0], None) is not None
    finally:
        await sched.stop()


async def wait_for_result(sched, block_id):
    while block_id not in sched.results:
        await asyncio.sleep(0.001)


async def test_previous_sentence_is_context_only_inside_the_same_section():
    a = Block(
        "b0", 0, 0, BlockKind.TEXT, (0, 0, 1, 1), "Layers are stacked in a chain.", section="6.4"
    )
    b = Block(
        "b1", 1, 0, BlockKind.TEXT, (0, 0, 1, 1), "Information flows backwards.", section="6.5"
    )
    c = Block(
        "b2", 2, 0, BlockKind.TEXT, (0, 0, 1, 1), "Each node stores its gradient.", section="6.5"
    )
    tr = Scripted("Các lớp xếp thành chuỗi.", "Thông tin chảy ngược.", "Mỗi nút lưu gradient.")
    sched = ReadingScheduler(
        Book("x", "t", 1, [a, b, c]),
        TranslationService(tr, MemoryCache(), Glossary([])),
        EventBus(),
    )
    sched.start()
    await run_until_idle(sched)
    await sched.stop()
    by_text = {p.rsplit("Translate:\n", 1)[-1]: p for p in tr.prompts}
    assert (
        "Previous sentence" not in by_text[b.text]
    )  # a new section starts: the old topic would mislead
    assert "Information flows backwards." in by_text[c.text]  # same section: context kept


def test_language_pair_sets_the_prompt_and_separates_the_cache():
    from scholarflow.core.pipeline import SYSTEM_PROMPT

    block = Block("b", 0, 0, BlockKind.TEXT, (0, 0, 1, 1), "A short paragraph.")
    cache = MemoryCache()
    vi = TranslationService(FakeTranslator(delay=0), cache, Glossary([]))
    fr = TranslationService(FakeTranslator(delay=0), cache, Glossary([]), 2, "en", "fr")
    zh_vi = TranslationService(FakeTranslator(delay=0), cache, Glossary([]), 2, "zh", "vi")
    assert vi.system == SYSTEM_PROMPT
    assert "into French" in fr.system and "Vietnamese" not in fr.system
    assert zh_vi.system.startswith("You translate Simplified Chinese")
    keys = {s.cache_key(block, None) for s in (vi, fr, zh_vi)}
    assert len(keys) == 3


def test_unknown_or_identical_languages_are_refused():
    with pytest.raises(ValueError):
        TranslationService(FakeTranslator(delay=0), MemoryCache(), Glossary([]), 2, "en", "xx")
    with pytest.raises(ValueError):
        TranslationService(FakeTranslator(delay=0), MemoryCache(), Glossary([]), 2, "vi", "vi")
