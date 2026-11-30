import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from .config import get_settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, value TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS memos (
    id TEXT PRIMARY KEY, ticker TEXT NOT NULL, strategy_id TEXT NOT NULL, as_of TEXT NOT NULL,
    created_at TEXT NOT NULL, stance TEXT, faithfulness REAL, record TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS holdings (ticker TEXT PRIMARY KEY, shares REAL);
CREATE TABLE IF NOT EXISTS strategies (id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL, rules TEXT NOT NULL);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = get_settings().app_db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


# --- tool cache -------------------------------------------------------------
def cache_get(key: str) -> Any | None:
    with connect() as c:
        row = c.execute("SELECT value FROM cache WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else None


def cache_set(key: str, value: Any) -> None:
    with connect() as c:
        c.execute(
            "INSERT OR REPLACE INTO cache (key, value, created_at) VALUES (?, ?, ?)",
            (key, json.dumps(value), _now()),
        )


# --- memos ------------------------------------------------------------------
def save_memo(record: dict) -> str:
    record = dict(record)
    record.setdefault("id", uuid.uuid4().hex[:12])
    record.setdefault("created_at", _now())
    with connect() as c:
        c.execute(
            "INSERT OR REPLACE INTO memos (id, ticker, strategy_id, as_of, created_at, stance, faithfulness, record)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                record["id"], record["ticker"], record["strategy_id"], record["as_of"], record["created_at"],
                record.get("stance"), record.get("faithfulness"), json.dumps(record),
            ),
        )
    return record["id"]


def get_memo(memo_id: str) -> dict | None:
    with connect() as c:
        row = c.execute("SELECT record FROM memos WHERE id = ?", (memo_id,)).fetchone()
    return json.loads(row["record"]) if row else None


def list_memos(limit: int = 50) -> list[dict]:
    with connect() as c:
        rows = c.execute(
            "SELECT id, ticker, strategy_id, as_of, created_at, stance, faithfulness FROM memos"
            " ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


# --- holdings ---------------------------------------------------------------
def get_holdings() -> list[dict]:
    with connect() as c:
        rows = c.execute("SELECT ticker, shares FROM holdings ORDER BY ticker").fetchall()
    return [{"ticker": r["ticker"], "shares": r["shares"]} for r in rows]


def set_holdings(holdings: list[dict]) -> None:
    with connect() as c:
        c.execute("DELETE FROM holdings")
        for h in holdings:
            ticker = h["ticker"].strip().upper()
            shares = float(h["shares"]) if h.get("shares") is not None else None
            c.execute("INSERT OR REPLACE INTO holdings (ticker, shares) VALUES (?, ?)", (ticker, shares))


# --- strategies -------------------------------------------------------------
def _strategy(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "name": row["name"], "description": row["description"], "rules": json.loads(row["rules"])}


def list_strategy_rows() -> list[dict]:
    with connect() as c:
        rows = c.execute("SELECT * FROM strategies ORDER BY rowid").fetchall()
    return [_strategy(r) for r in rows]


def get_strategy_row(sid: str) -> dict | None:
    with connect() as c:
        row = c.execute("SELECT * FROM strategies WHERE id = ?", (sid,)).fetchone()
    return _strategy(row) if row else None


def upsert_strategy(s: dict) -> None:
    with connect() as c:
        c.execute(
            "INSERT INTO strategies (id, name, description, rules) VALUES (?, ?, ?, ?)"
            " ON CONFLICT(id) DO UPDATE SET name = excluded.name, description = excluded.description,"
            " rules = excluded.rules",
            (s["id"], s["name"], s["description"], json.dumps(s["rules"])),
        )
