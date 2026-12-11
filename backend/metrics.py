import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

METRICS_PATH = Path(os.getenv("LOCALAPPDATA") or Path.home()) / "WhyDidItCrash" / "metrics.db"

FIELDS = ("cpu_load", "memory_load", "commit_load", "gpu_temp", "gpu_load", "zone_temp")
KEEP = timedelta(days=7)
WINDOW = timedelta(minutes=5)
MAX_GAP = timedelta(minutes=1)


class MetricsWriter:
    def __init__(self):
        METRICS_PATH.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(METRICS_PATH, isolation_level=None)
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA synchronous = FULL")
        columns = ", ".join(f"{field} INTEGER" for field in FIELDS)
        self._conn.execute(f"CREATE TABLE IF NOT EXISTS samples (time INTEGER PRIMARY KEY, {columns})")

    def add(self, moment, values):
        marks = ", ".join("?" * (len(FIELDS) + 1))
        self._conn.execute(f"INSERT OR REPLACE INTO samples VALUES ({marks})",
                           (int(moment.timestamp()), *(values[field] for field in FIELDS)))

    def remove_old(self, now):
        self._conn.execute("DELETE FROM samples WHERE time < ?", (int((now - KEEP).timestamp()),))

    def close(self):
        self._conn.close()


def load_samples(start, end):
    if not METRICS_PATH.is_file():
        return []
    with closing(sqlite3.connect(METRICS_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM samples WHERE time BETWEEN ? AND ? ORDER BY time",
                            (int(start.timestamp()), int(end.timestamp()))).fetchall()
    return [{**row, "time": datetime.fromtimestamp(row["time"], timezone.utc).astimezone()} for row in map(dict, rows)]


def samples_before_crash(incident, dump=None):
    alive = dump["crashed_at"] if dump else incident["last_alive"]
    if alive is None:
        return []
    samples = load_samples(alive - WINDOW, incident["first_time"])
    if not samples or samples[-1]["time"] < alive - MAX_GAP:
        return []
    return [s for s in samples if s["time"] >= samples[-1]["time"] - WINDOW]
