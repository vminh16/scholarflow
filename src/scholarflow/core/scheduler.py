"""Reading-position scheduler: translate what the reader looks at first, then prefetch ahead.

The leading pane reports an inclusive range of visible blocks. Workers translate that range
in order, then prefetch beyond its end and fill in behind it. Chapter look-ahead runs once
the reading window is done. A hover pin can move one block to the front of the queue.
"""

import asyncio
import logging

from scholarflow.core.events import EventBus
from scholarflow.core.models import Block, Book, Status, Translation
from scholarflow.core.pipeline import TranslationService

log = logging.getLogger(__name__)
RETRY_AFTER_S = 10


class ReadingScheduler:
    def __init__(
        self,
        book: Book,
        service: TranslationService,
        bus: EventBus,
        workers: int = 1,
        prefetch_pages: int = 2,
    ):
        self.book = book
        self.service = service
        self.bus = bus
        self.workers = workers
        self.prefetch_pages = prefetch_pages
        self.results: dict[str, Translation] = {}
        self.pending: set[int] = set()
        self.running: set[str] = set()  # block ids being translated right now
        self.ahead: tuple[int, int] | None = (
            None  # block indices to translate once the window is done
        )
        self._gen: dict[str, int] = {}  # bumped by requeue: a run that started earlier is stale
        self._runs: dict[str, asyncio.Task] = {}  # cancelled on requeue or a focus jump
        self.focus: int | None = 0
        self.focus_last = 0
        self._pin: int | None = None
        self._by_id = {b.id: b for b in book.blocks}
        self._wake = asyncio.Event()
        self._tasks: list[asyncio.Task] = []
        self.requeue(b.index for b in book.blocks)

    # -- public API -------------------------------------------------------------
    def set_focus(
        self, index: int | None, pin: bool = False, *, last: int | None = None
    ) -> int | None:
        """Replace the reading range, or boost one pointed-at block (UC8)."""
        if index is None:
            self.focus = self._pin = None
            self._wake.set()
            return None
        end = len(self.book.blocks) - 1
        index = max(0, min(index, end))
        if pin:
            if index not in self.pending:
                return index
            self._pin = index
        else:
            self.focus = index
            self.focus_last = index if last is None else max(index, min(last, end))
            if self._pin is not None and not index <= self._pin <= self.focus_last:
                self._pin = None
        lo, hi = self._window()
        # free the CPU only when something on screen waits; otherwise an ahead run keeps going
        waits = any(lo <= self.book.blocks[i].page <= hi for i in self.pending)
        for block_id, run in list(self._runs.items()):
            block = self._by_id[block_id]
            # A hover only boosts queued work; never discard work still in the window.
            should_yield = not pin and waits and not lo <= block.page <= hi
            if should_yield and not run.cancelling() and run.cancel():
                self.pending.add(block.index)
                self.bus.publish({"type": "status", "id": block_id, "status": Status.PENDING})
        self._wake.set()
        return index

    def set_ahead(self, first: int | None, last: int | None) -> None:
        """Translate blocks first..last (a chapter) whenever the reading window has nothing left."""
        self.ahead = None if first is None or last is None else (first, last)
        self._wake.set()

    def _window(self) -> tuple[int, int]:
        if self.focus is None:
            return 0, -1  # empty viewport
        blocks = self.book.blocks
        first_page = blocks[self.focus].page if blocks else 0
        last_page = blocks[self.focus_last].page if blocks else 0
        # Keep the existing look-ahead and include at least the next page after the visible range.
        return first_page - 1, max(
            first_page + self.prefetch_pages, last_page + min(1, self.prefetch_pages)
        )

    def requeue(self, indices) -> None:
        """(Re)translate these blocks, e.g. after a glossary change. Cache hits resolve instantly."""
        for i in indices:
            block = self.book.blocks[i]
            if not block.kind.translatable:
                continue
            self._gen[block.id] = self._gen.get(block.id, 0) + 1
            if run := self._runs.get(block.id):
                run.cancel()
            had = self.results.pop(block.id, None) or block.id in self.running
            if hit := self.service.cached(block, self._previous(block)):
                self.results[block.id] = hit
                self.pending.discard(i)
                self.bus.publish({"type": "done", **dump_translation(hit)})
            else:
                self.pending.add(i)
                if had:  # the reader drops the old text and ignores the stale stream's deltas
                    self.bus.publish({"type": "status", "id": block.id, "status": Status.PENDING})
        self._wake.set()

    def start(self) -> None:
        self._tasks = [asyncio.create_task(self._worker()) for _ in range(self.workers)]

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    # -- internals ----------------------------------------------------------------
    def next_index(self) -> int | None:
        available = self.pending - {self._by_id[block_id].index for block_id in self.running}
        if self._pin in available:
            return self._pin
        lo, hi = self._window()
        window = [i for i in available if lo <= self.book.blocks[i].page <= hi]
        if window and self.focus is not None:
            # Indices from focus onward cover the visible range first, then the pages ahead.
            focus = self.focus
            return min(window, key=lambda i: (i < focus, abs(i - focus)))
        if self.ahead:  # the reader has everything near them: read on for them, in order
            first, last = self.ahead
            return min((i for i in available if first <= i <= last), default=None)
        return None

    def _previous(self, block: Block) -> Block | None:
        for b in reversed(self.book.blocks[: block.index]):
            if b.kind.translatable:
                # context only from the same section: a jump target has no "previous paragraph"
                return b if b.page >= block.page - 1 and b.section == block.section else None
        return None

    async def _worker(self) -> None:
        while True:
            idx = self.next_index()
            if idx is None:
                self._wake.clear()
                await self._wake.wait()
                continue
            self.pending.discard(idx)
            if idx == self._pin:
                self._pin = None
            block = self.book.blocks[idx]
            gen = self._gen.get(block.id, 0)
            self.running.add(block.id)
            self.bus.publish({"type": "status", "id": block.id, "status": Status.RUNNING})
            run = asyncio.create_task(
                self.service.translate(
                    block,
                    self._previous(block),
                    on_delta=lambda bid, d: self.bus.publish({"type": "delta", "id": bid, "d": d}),
                    on_reset=lambda bid: self.bus.publish({"type": "reset", "id": bid}),
                )
            )
            self._runs[block.id] = run
            try:
                result = await run
            except asyncio.CancelledError:
                if asyncio.current_task().cancelling():
                    raise  # stop(): this worker itself is cancelled
                continue  # requeue() cancelled the run: the block is pending again
            except Exception as exc:  # one bad block must not stop the reader
                log.exception("translation failed for %s", block.id)
                result = Translation(block.id, "", Status.ERROR, [str(exc)])
                # e.g. llama-server still loading: try again later unless requeued meanwhile
                asyncio.get_running_loop().call_later(RETRY_AFTER_S, self._retry, idx, gen)
            finally:
                self.running.discard(block.id)
                self._runs.pop(block.id, None)
            if self._gen.get(block.id, 0) != gen:  # requeued (glossary edit) while running
                continue
            self.results[block.id] = result
            self.bus.publish({"type": "done", **dump_translation(result)})

    def _retry(self, idx: int, gen: int) -> None:
        if self._gen.get(self.book.blocks[idx].id, 0) == gen:
            self.requeue([idx])


def dump_translation(t: Translation) -> dict:
    return {"id": t.block_id, "text": t.text, "status": t.status, "issues": t.issues}
