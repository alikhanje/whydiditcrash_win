import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.dumps import from_json, to_json

DB_PATH = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "WhyDidItCrash" / "history.db"

SAME_INCIDENT = timedelta(seconds=120)

SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY,
    occurred_at TEXT NOT NULL UNIQUE,
    last_alive TEXT,
    type TEXT NOT NULL,
    stop_code INTEGER,
    stop_params TEXT
);
CREATE TABLE IF NOT EXISTS dumps (
    file TEXT PRIMARY KEY,
    content TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chats (
    incident INTEGER PRIMARY KEY,
    content TEXT NOT NULL
);
"""


@contextmanager
def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            conn.executescript(SCHEMA)
            yield conn
    finally:
        conn.close()


def to_text(moment):
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds") if moment else None


def from_text(text):
    return datetime.fromisoformat(text).astimezone() if text else None


def save_incidents(incidents):
    with connect() as conn:
        return [incident for incident in incidents if _save(conn, incident)]


def _save(conn, incident):
    start = incident["first_time"]
    bugcheck = incident["bugcheck"]
    values = {
        "occurred_at": to_text(start),
        "last_alive": to_text(incident["last_alive"]),
        "type": incident["type"],
        "stop_code": bugcheck["code"] if bugcheck else None,
        "stop_params": json.dumps(bugcheck["params"]) if bugcheck else None,
    }
    saved = conn.execute(
        "SELECT * FROM incidents WHERE occurred_at BETWEEN ? AND ? ORDER BY occurred_at LIMIT 1",
        (to_text(start - SAME_INCIDENT), to_text(start + SAME_INCIDENT)),
    ).fetchone()

    if saved is None:
        conn.execute(
            """
            INSERT INTO incidents (occurred_at, last_alive, type, stop_code, stop_params)
            VALUES (:occurred_at, :last_alive, :type, :stop_code, :stop_params)
            """,
            values,
        )
        return True

    if values["stop_code"] is None and saved["stop_code"] is not None:
        for key in ("type", "stop_code", "stop_params"):
            values[key] = saved[key]
    values["last_alive"] = values["last_alive"] or saved["last_alive"]
    values["occurred_at"] = min(values["occurred_at"], saved["occurred_at"])
    conn.execute(
        """
        UPDATE incidents SET occurred_at = :occurred_at, last_alive = :last_alive, type = :type,
            stop_code = :stop_code, stop_params = :stop_params
        WHERE id = :id
        """,
        {**values, "id": saved["id"]},
    )
    return False


def load_incidents(hours):
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM incidents WHERE occurred_at >= ? ORDER BY occurred_at", (to_text(since),)
        ).fetchall()
    return [
        {
            "first_time": from_text(row["occurred_at"]),
            "last_alive": from_text(row["last_alive"]),
            "type": row["type"],
            "bugcheck": None if row["stop_code"] is None else {
                "code": row["stop_code"], "params": json.loads(row["stop_params"]),
            },
        }
        for row in rows
    ]


def save_dumps(dumps):
    with connect() as conn:
        conn.executemany("INSERT OR REPLACE INTO dumps (file, content) VALUES (?, ?)",
                         [(d["file"], to_json(d)) for d in dumps])


def load_dumps():
    with connect() as conn:
        return [from_json(row["content"]) for row in conn.execute("SELECT content FROM dumps ORDER BY file")]


def save_chat(incident, chat):
    with connect() as conn:
        conn.execute("INSERT OR REPLACE INTO chats (incident, content) VALUES (?, ?)",
                     (incident, json.dumps(chat, ensure_ascii=False)))


def load_chat(incident):
    with connect() as conn:
        row = conn.execute("SELECT content FROM chats WHERE incident = ?", (incident,)).fetchone()
    return json.loads(row["content"]) if row else None


def delete_chat(incident):
    with connect() as conn:
        conn.execute("DELETE FROM chats WHERE incident = ?", (incident,))
