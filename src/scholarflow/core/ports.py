"""Ports (hexagonal architecture): the core depends on these, adapters implement them."""

from collections.abc import AsyncIterator
from typing import Protocol

from scholarflow.core.annotations import Annotation, ReaderState
from scholarflow.core.models import Book


class TranslationTruncated(Exception):
    """The model exhausted its output budget; partial text must fail QA."""


class Translator(Protocol):
    name: str  # model identity, part of the cache key

    def stream(self, system: str, user: str, *, max_tokens: int = 1024) -> AsyncIterator[str]:
        """Yield chunks within the budget; raise TranslationTruncated on a token-limit finish."""
        ...


class TranslationCache(Protocol):
    def get(self, key: str) -> str | None: ...

    def put(self, key: str, text: str) -> None: ...


class BookParser(Protocol):
    def parse(self, path: str) -> Book: ...


class AnnotationStore(Protocol):
    """Highlights, notes and the reading position, kept outside the PDF file."""

    def list(self, book_id: str) -> list[Annotation]: ...

    def put(self, annotation: Annotation) -> Annotation:
        """Insert or replace; keeps `created` of an existing annotation, sets `updated`."""
        ...

    def delete(self, book_id: str, ann_id: str) -> bool: ...

    def get_state(self, book_id: str) -> ReaderState | None: ...

    def put_state(self, state: ReaderState) -> None: ...
