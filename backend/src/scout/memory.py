"""Long-term memory: user preferences in the LangGraph Store.

Role in the graph: the checkpointer remembers *one run* (thread); the Store
remembers *the user across runs*. ``intake`` reads saved preferences (e.g.
currency) and ``save_preferences`` writes explicit ones at the end of a run.
Namespace: ``("preferences", user_id)``, key ``"prefs"``.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langgraph.store.base import BaseStore
from langgraph.store.sqlite import SqliteStore

NAMESPACE = "preferences"
KEY = "prefs"


def open_store(path: Path) -> SqliteStore:
    """SQLite-backed store so preferences survive process restarts."""
    path.parent.mkdir(parents=True, exist_ok=True)
    store = SqliteStore(sqlite3.connect(str(path), check_same_thread=False, isolation_level=None))
    store.setup()
    return store


def load_prefs(store: BaseStore | None, user_id: str | None) -> dict[str, Any]:
    if store is None or not user_id:
        return {}
    item = store.get((NAMESPACE, user_id), KEY)
    if not item:
        return {}
    # Ignore placeholder values that older runs may have saved (e.g. "NULL").
    return {
        k: v
        for k, v in item.value.items()
        if not (isinstance(v, str) and v.strip().lower() in {"", "null", "none"})
    }


def save_prefs(store: BaseStore | None, user_id: str | None, prefs: dict[str, Any]) -> None:
    if store is None or not user_id or not prefs:
        return
    merged = load_prefs(store, user_id) | prefs | {"updated_at": datetime.now(UTC).isoformat()}
    store.put((NAMESPACE, user_id), KEY, merged)
