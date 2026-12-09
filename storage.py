"""Минимальное хранилище: только ID пользователя ВК, текущий шаг и активное задание.
Имена, тексты сообщений и другие персональные данные НЕ сохраняются."""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone


def _now():
    return datetime.now(timezone.utc)


class Storage:
    def __init__(self, path: str):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS users ("
            "uid INTEGER PRIMARY KEY, state TEXT NOT NULL DEFAULT '{}', "
            "task_id TEXT, task_at TEXT, updated TEXT NOT NULL)")
        self.db.commit()

    def _touch(self, uid):
        self.db.execute("INSERT OR IGNORE INTO users(uid, updated) VALUES(?, ?)", (uid, _now().isoformat()))

    def load(self, uid: int) -> dict:
        row = self.db.execute("SELECT state FROM users WHERE uid=?", (uid,)).fetchone()
        try:
            return json.loads(row[0]) if row else {}
        except ValueError:
            return {}

    def save(self, uid: int, state: dict):
        self._touch(uid)
        self.db.execute("UPDATE users SET state=?, updated=? WHERE uid=?",
                        (json.dumps(state, ensure_ascii=False), _now().isoformat(), uid))
        self.db.commit()

    def get_active_task(self, uid: int):
        row = self.db.execute("SELECT task_id, task_at FROM users WHERE uid=?", (uid,)).fetchone()
        return (row[0], row[1]) if row and row[0] else (None, None)

    def set_active_task(self, uid: int, task_id: str | None):
        self._touch(uid)
        self.db.execute("UPDATE users SET task_id=?, task_at=?, updated=? WHERE uid=?",
                        (task_id, _now().isoformat() if task_id else None, _now().isoformat(), uid))
        self.db.commit()

    def delete(self, uid: int):
        self.db.execute("DELETE FROM users WHERE uid=?", (uid,))
        self.db.commit()

    def purge_older_than(self, days: int) -> int:
        limit = (_now() - timedelta(days=days)).isoformat()
        cur = self.db.execute("DELETE FROM users WHERE updated < ?", (limit,))
        self.db.commit()
        return cur.rowcount
