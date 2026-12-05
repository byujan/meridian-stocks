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
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE, password_hash TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL, expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS user_holdings (
    user_id TEXT NOT NULL, ticker TEXT NOT NULL, shares REAL, PRIMARY KEY (user_id, ticker)
);
CREATE TABLE IF NOT EXISTS portfolio_runs (
    id TEXT PRIMARY KEY, user_id TEXT NOT NULL, created_at TEXT NOT NULL, result TEXT NOT NULL
);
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
        _migrate(conn)
        yield conn
        conn.commit()
    finally:
        conn.close()


def _migrate(conn: sqlite3.Connection) -> None:
    """Older databases have memos without an owner column or a portfolio-review link."""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(memos)")}
    if "user_id" not in cols:
        conn.execute("ALTER TABLE memos ADD COLUMN user_id TEXT")
    if "portfolio_run_id" not in cols:
        conn.execute("ALTER TABLE memos ADD COLUMN portfolio_run_id TEXT")
        for row in conn.execute("SELECT id, result FROM portfolio_runs").fetchall():
            _tag_memos(conn, row["id"], json.loads(row["result"]))


def _tag_memos(conn: sqlite3.Connection, run_id: str, result: dict) -> None:
    ids = [r["memo_id"] for r in result.get("rows", []) if r.get("memo_id")]
    conn.executemany("UPDATE memos SET portfolio_run_id = ? WHERE id = ?", [(run_id, i) for i in ids])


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
def save_memo(record: dict, user_id: str | None = None, portfolio_run_id: str | None = None) -> str:
    """portfolio_run_id links a memo to the portfolio review it was written for, so it is shown with that review."""
    record = dict(record)
    record.setdefault("id", uuid.uuid4().hex[:12])
    record.setdefault("created_at", _now())
    with connect() as c:
        c.execute(
            "INSERT OR REPLACE INTO memos (id, ticker, strategy_id, as_of, created_at, stance, faithfulness, record,"
            " user_id, portfolio_run_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                record["id"], record["ticker"], record["strategy_id"], record["as_of"], record["created_at"],
                record.get("stance"), record.get("faithfulness"), json.dumps(record), user_id, portfolio_run_id,
            ),
        )
    return record["id"]


def get_memo(memo_id: str, user_id: str | None = None) -> dict | None:
    """With user_id, returns the memo only if that user owns it. Without, any memo (CLI and evals)."""
    with connect() as c:
        if user_id is None:
            row = c.execute("SELECT record, portfolio_run_id FROM memos WHERE id = ?", (memo_id,)).fetchone()
        else:
            row = c.execute("SELECT record, portfolio_run_id FROM memos WHERE id = ? AND user_id = ?",
                            (memo_id, user_id)).fetchone()
    return {**json.loads(row["record"]), "portfolio_run_id": row["portfolio_run_id"]} if row else None


def update_memo_record(memo_id: str, patch: dict) -> None:
    """Merge fields into a saved memo's record, e.g. its financial analysis."""
    with connect() as c:
        row = c.execute("SELECT record FROM memos WHERE id = ?", (memo_id,)).fetchone()
        if row is None:
            return
        c.execute("UPDATE memos SET record = ? WHERE id = ?", (json.dumps({**json.loads(row["record"]), **patch}), memo_id))


def list_memos(user_id: str | None = None, limit: int = 50) -> list[dict]:
    where, args = ("WHERE user_id = ?", (user_id, limit)) if user_id is not None else ("", (limit,))
    with connect() as c:
        rows = c.execute(
            "SELECT id, ticker, strategy_id, as_of, created_at, stance, faithfulness, portfolio_run_id, record FROM memos"
            f" {where} ORDER BY created_at DESC, rowid DESC LIMIT ?",
            args,
        ).fetchall()
    out = []
    for r in rows:
        row = dict(r)
        rules = ((json.loads(row.pop("record")).get("analysts") or {}).get("strategy") or {}).get("rules") or []
        row["rules_met"] = sum(1 for x in rules if x.get("result") == "pass")
        row["rules_total"] = len(rules)
        out.append(row)
    return out


# --- holdings ---------------------------------------------------------------
def get_holdings(user_id: str) -> list[dict]:
    with connect() as c:
        rows = c.execute("SELECT ticker, shares FROM user_holdings WHERE user_id = ? ORDER BY ticker", (user_id,)).fetchall()
    return [{"ticker": r["ticker"], "shares": r["shares"]} for r in rows]


def set_holdings(user_id: str, holdings: list[dict]) -> None:
    with connect() as c:
        c.execute("DELETE FROM user_holdings WHERE user_id = ?", (user_id,))
        for h in holdings:
            ticker = h["ticker"].strip().upper()
            shares = float(h["shares"]) if h.get("shares") is not None else None
            c.execute("INSERT OR REPLACE INTO user_holdings (user_id, ticker, shares) VALUES (?, ?, ?)",
                      (user_id, ticker, shares))


# --- portfolio run results ---------------------------------------------------
def save_portfolio_run(run_id: str, user_id: str, result: dict) -> None:
    with connect() as c:
        c.execute("INSERT OR REPLACE INTO portfolio_runs (id, user_id, created_at, result) VALUES (?, ?, ?, ?)",
                  (run_id, user_id, _now(), json.dumps(result)))
        _tag_memos(c, run_id, result)


def get_portfolio_run(run_id: str, user_id: str) -> dict | None:
    with connect() as c:
        row = c.execute("SELECT result FROM portfolio_runs WHERE id = ? AND user_id = ?", (run_id, user_id)).fetchone()
    return json.loads(row["result"]) if row else None


def list_portfolio_runs(user_id: str, limit: int = 20) -> list[dict]:
    """Past portfolio reviews, newest first, without the per-holding theses."""
    with connect() as c:
        rows = c.execute("SELECT result FROM portfolio_runs WHERE user_id = ? ORDER BY created_at DESC, rowid DESC LIMIT ?",
                         (user_id, limit)).fetchall()
    out = []
    for r in rows:
        res = json.loads(r["result"])
        stances = [row.get("stance") for row in res.get("rows", [])]
        out.append({"run_id": res["run_id"], "created_at": res["created_at"], "strategy_id": res["strategy_id"],
                    "tickers": res["tickers"],
                    "counts": {k: stances.count(k) for k in ("Bullish", "Neutral", "Bearish")} | {
                        "failed": sum(1 for row in res.get("rows", []) if row.get("error"))}})
    return out


def last_portfolio_run(user_id: str) -> dict | None:
    with connect() as c:
        row = c.execute("SELECT result FROM portfolio_runs WHERE user_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 1",
                        (user_id,)).fetchone()
    return json.loads(row["result"]) if row else None


# --- users and sessions -----------------------------------------------------
def count_users() -> int:
    with connect() as c:
        return c.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def create_user(username: str, password_hash: str) -> dict:
    """Creates a user. The first account also claims data saved before accounts existed."""
    user = {"id": uuid.uuid4().hex[:16], "username": username, "created_at": _now()}
    with connect() as c:
        first = c.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
        c.execute("INSERT INTO users (id, username, password_hash, created_at) VALUES (?, ?, ?, ?)",
                  (user["id"], username, password_hash, user["created_at"]))
        if first:
            c.execute("UPDATE memos SET user_id = ? WHERE user_id IS NULL", (user["id"],))
            c.execute("INSERT OR IGNORE INTO user_holdings (user_id, ticker, shares) SELECT ?, ticker, shares FROM holdings",
                      (user["id"],))
            c.execute("DELETE FROM holdings")
    return user


def get_user_by_name(username: str) -> dict | None:
    with connect() as c:
        row = c.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    return dict(row) if row else None


def create_session(token_hash: str, user_id: str, expires_at: str) -> None:
    with connect() as c:
        c.execute("DELETE FROM sessions WHERE expires_at < ?", (_now(),))
        c.execute("INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                  (token_hash, user_id, _now(), expires_at))


def get_session_user(token_hash: str) -> dict | None:
    with connect() as c:
        row = c.execute(
            "SELECT u.id, u.username, u.created_at FROM sessions s JOIN users u ON u.id = s.user_id"
            " WHERE s.token_hash = ? AND s.expires_at > ?", (token_hash, _now())).fetchone()
    return dict(row) if row else None


def delete_session(token_hash: str) -> None:
    with connect() as c:
        c.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))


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
