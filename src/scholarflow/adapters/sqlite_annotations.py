"""AnnotationStore (repository) backed by SQLite, next to the translation cache (docs/02 §3)."""

import json
import sqlite3
from dataclasses import asdict, replace
from pathlib import Path

from scholarflow.core.annotations import Annotation, ReaderState, now


def _load(raw: str) -> Annotation:
    d = json.loads(raw)
    d["rects"] = [tuple(r) for r in d["rects"]]
    return Annotation(**d)


class SqliteAnnotationStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        with self._db:
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS annotations ("
                " book_id TEXT NOT NULL, id TEXT NOT NULL, page INTEGER NOT NULL, body TEXT NOT NULL,"
                " PRIMARY KEY (book_id, id))"
            )
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS reader_state (book_id TEXT PRIMARY KEY, body TEXT NOT NULL)"
            )

    def list(self, book_id: str) -> list[Annotation]:
        rows = self._db.execute(
            "SELECT body FROM annotations WHERE book_id = ? ORDER BY page, rowid", (book_id,)
        )
        return [_load(r[0]) for r in rows]

    def put(self, annotation: Annotation) -> Annotation:
        with self._db:  # one transaction: a crash never leaves half a row
            old = self._db.execute(
                "SELECT body FROM annotations WHERE book_id = ? AND id = ?",
                (annotation.book_id, annotation.id),
            ).fetchone()
            t = now()
            a = replace(annotation, created=_load(old[0]).created if old else t, updated=t)
            self._db.execute(
                "INSERT OR REPLACE INTO annotations VALUES (?, ?, ?, ?)",
                (a.book_id, a.id, a.page, json.dumps(asdict(a), ensure_ascii=False)),
            )
        return a

    def delete(self, book_id: str, ann_id: str) -> bool:
        with self._db:
            cur = self._db.execute(
                "DELETE FROM annotations WHERE book_id = ? AND id = ?", (book_id, ann_id)
            )
        return cur.rowcount > 0

    def get_state(self, book_id: str) -> ReaderState | None:
        row = self._db.execute(
            "SELECT body FROM reader_state WHERE book_id = ?", (book_id,)
        ).fetchone()
        return ReaderState(**json.loads(row[0])) if row else None

    def put_state(self, state: ReaderState) -> None:
        with self._db:
            self._db.execute(
                "INSERT OR REPLACE INTO reader_state VALUES (?, ?)",
                (state.book_id, json.dumps(asdict(state))),
            )


class MemoryAnnotationStore:
    """For tests and the fake backend."""

    def __init__(self):
        self._items: dict[tuple[str, str], Annotation] = {}
        self._states: dict[str, ReaderState] = {}

    def list(self, book_id: str) -> list[Annotation]:
        return sorted(
            (a for (b, _), a in self._items.items() if b == book_id), key=lambda a: a.page
        )

    def put(self, annotation: Annotation) -> Annotation:
        old = self._items.get((annotation.book_id, annotation.id))
        t = now()
        a = replace(annotation, created=old.created if old else t, updated=t)
        self._items[(a.book_id, a.id)] = a
        return a

    def delete(self, book_id: str, ann_id: str) -> bool:
        return self._items.pop((book_id, ann_id), None) is not None

    def get_state(self, book_id: str) -> ReaderState | None:
        return self._states.get(book_id)

    def put_state(self, state: ReaderState) -> None:
        self._states[state.book_id] = state
