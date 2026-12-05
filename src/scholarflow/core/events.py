"""In-process pub/sub (observer) that fans translation events out to every open reader tab."""

import asyncio


class _Subscription:
    def __init__(self, subscribers: set[asyncio.Queue[dict]], q: asyncio.Queue[dict]) -> None:
        self._subscribers = subscribers
        self._q = q

    def __aiter__(self) -> "_Subscription":
        return self

    async def __anext__(self) -> dict:
        try:
            return await self._q.get()
        except BaseException:
            self._subscribers.discard(self._q)
            raise

    async def aclose(self) -> None:
        self._subscribers.discard(self._q)


class EventBus:
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[dict]] = set()

    def publish(self, event: dict) -> None:
        for q in self._subscribers:
            q.put_nowait(event)

    def subscribe(self) -> _Subscription:
        """Registers at once (not at the first iteration), so no event falls in between."""
        q: asyncio.Queue[dict] = asyncio.Queue()
        self._subscribers.add(q)
        return _Subscription(self._subscribers, q)
