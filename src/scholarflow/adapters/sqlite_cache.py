"""Translation cache (repository) backed by SQLite: survives restarts, shared across books."""

import sqlite3
from pathlib import Path


class SqliteCache:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS translations (key TEXT PRIMARY KEY, text TEXT NOT NULL)"
        )

    def get(self, key: str) -> str | None:
        row = self._db.execute("SELECT text FROM translations WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None

    def put(self, key: str, text: str) -> None:
        with self._db:
            self._db.execute("INSERT OR REPLACE INTO translations VALUES (?, ?)", (key, text))


class MemoryCache(dict):
    """For tests."""

    def put(self, key: str, text: str) -> None:
        self[key] = text
