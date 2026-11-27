"""Tiny JSON store: per-chat watchlist and daily-report time."""
from __future__ import annotations

import json
import threading
from pathlib import Path

DEFAULT_PATH = Path(__file__).parent / "data" / "store.json"


class Store:
    def __init__(self, path: Path = DEFAULT_PATH):
        self.path = path
        self._lock = threading.Lock()
        self._data: dict[str, dict] = {}
        if path.exists():
            self._data = json.loads(path.read_text(encoding="utf-8"))

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def _chat(self, chat_id: int) -> dict:
        return self._data.setdefault(str(chat_id), {"tickers": [], "daily": None})

    def tickers(self, chat_id: int) -> list[str]:
        return list(self._chat(chat_id)["tickers"])

    def add(self, chat_id: int, tickers: list[str]) -> list[str]:
        with self._lock:
            cur = self._chat(chat_id)["tickers"]
            added = [t for t in tickers if t not in cur]
            cur.extend(added)
            self._save()
            return added

    def remove(self, chat_id: int, tickers: list[str]) -> list[str]:
        with self._lock:
            cur = self._chat(chat_id)["tickers"]
            removed = [t for t in tickers if t in cur]
            self._chat(chat_id)["tickers"] = [t for t in cur if t not in removed]
            self._save()
            return removed

    def set_daily(self, chat_id: int, hhmm: str | None):
        with self._lock:
            self._chat(chat_id)["daily"] = hhmm
            self._save()

    def daily_schedules(self) -> dict[int, str]:
        return {int(k): v["daily"] for k, v in self._data.items() if v.get("daily")}
