"""SQLite persistence for attempts and QA sessions."""

from __future__ import annotations

import json
import sqlite3
import time
from typing import Any

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    mode TEXT NOT NULL,
    item_id TEXT,
    label TEXT,
    transcript TEXT,
    duration REAL,
    score REAL,
    band TEXT,
    metrics TEXT,
    feedback TEXT,
    audio TEXT,
    extra TEXT
);
CREATE INDEX IF NOT EXISTS idx_attempts_mode ON attempts(mode);
CREATE INDEX IF NOT EXISTS idx_attempts_ts ON attempts(ts);
"""


def _conn() -> sqlite3.Connection:
    path = config.db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def _ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(attempts)")}
    if "extra" not in cols:
        conn.execute("ALTER TABLE attempts ADD COLUMN extra TEXT")
    conn.commit()


def init() -> None:
    with _conn() as conn:
        _ensure_schema(conn)


def init_for(uid: str) -> None:
    """Create one student's database without touching the request context."""
    path = config.USERS_DIR / uid / "trainer.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        _ensure_schema(conn)
    finally:
        conn.close()


def add(**row: Any) -> int:
    payload = {
        "ts": time.time(),
        "mode": row.get("mode", "retell"),
        "item_id": row.get("item_id"),
        "label": row.get("label"),
        "transcript": row.get("transcript"),
        "duration": row.get("duration"),
        "score": row.get("score"),
        "band": row.get("band"),
        "metrics": json.dumps(row.get("metrics") or {}, ensure_ascii=False),
        "feedback": json.dumps(row.get("feedback") or {}, ensure_ascii=False),
        "audio": row.get("audio"),
        "extra": json.dumps(row.get("extra") or {}, ensure_ascii=False),
    }
    with _conn() as conn:
        cur = conn.execute(
            """INSERT INTO attempts
               (ts,mode,item_id,label,transcript,duration,score,band,metrics,feedback,audio,extra)
               VALUES (:ts,:mode,:item_id,:label,:transcript,:duration,:score,:band,:metrics,:feedback,:audio,:extra)""",
            payload,
        )
        return int(cur.lastrowid)


def _row(row: sqlite3.Row) -> dict:
    d = dict(row)
    for key in ("metrics", "feedback", "extra"):
        try:
            d[key] = json.loads(d[key]) if d[key] else {}
        except Exception:  # noqa: BLE001
            d[key] = {}
    return d


def recent(limit: int = 30, mode: str | None = None) -> list[dict]:
    sql = "SELECT * FROM attempts"
    args: list[Any] = []
    if mode:
        sql += " WHERE mode = ?"
        args.append(mode)
    sql += " ORDER BY ts DESC LIMIT ?"
    args.append(limit)
    with _conn() as conn:
        return [_row(r) for r in conn.execute(sql, args)]


def get(attempt_id: int) -> dict | None:
    with _conn() as conn:
        row = conn.execute("SELECT * FROM attempts WHERE id = ?", (attempt_id,)).fetchone()
    return _row(row) if row else None


def summary() -> dict:
    with _conn() as conn:
        rows = conn.execute(
            """SELECT mode, COUNT(*) n, AVG(score) avg_score, MAX(score) best, MAX(ts) last_ts
               FROM attempts WHERE score IS NOT NULL GROUP BY mode"""
        ).fetchall()
        total = conn.execute("SELECT COUNT(*) c FROM attempts").fetchone()["c"]
        day_rows = conn.execute(
            "SELECT date(ts,'unixepoch','localtime') d, COUNT(*) n FROM attempts GROUP BY d ORDER BY d DESC LIMIT 60"
        ).fetchall()
    by_mode = {
        r["mode"]: {"count": r["n"], "avg": round(r["avg_score"], 1) if r["avg_score"] else None,
                    "best": round(r["best"], 1) if r["best"] else None, "last": r["last_ts"]}
        for r in rows
    }
    days = [r["d"] for r in day_rows]
    import datetime as _dt

    streak = 0
    cursor = _dt.date.today()
    day_set = set(days)
    if cursor.isoformat() not in day_set:
        cursor -= _dt.timedelta(days=1)
    while cursor.isoformat() in day_set:
        streak += 1
        cursor -= _dt.timedelta(days=1)
    today = _dt.date.today().isoformat()
    today_count = next((r["n"] for r in day_rows if r["d"] == today), 0)
    return {"total": total, "by_mode": by_mode, "active_days": len(days), "streak": streak,
            "days": days[:14], "today_count": today_count}
