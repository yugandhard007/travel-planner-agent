"""Long-term user memory in SQLite, separate from world knowledge (the guides).

Three kinds, each with a clear job:
    profile  (semantic)   stable facts: home city, budget tier, diet, group size
    trips    (episodic)   past or planned trips: where, when, what they thought
    rules    (procedural) how to plan for this user: "always add a rest day"

Short-term memory is the running message list inside one chat (see agent.py).
The agent writes long-term memory through tools (remember_fact, log_trip,
add_rule) and every new chat starts with `recall()` in the system prompt.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .config import get_settings

ALLOWED_FACTS = {
    "home_city", "budget_tier", "daily_budget_inr", "diet", "group_size",
    "interests", "avoid", "pace", "travel_months", "name",
}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


class Memory:
    def __init__(self, user_id: str = "default", db_path: Path | None = None):
        self.user = user_id
        self.con = sqlite3.connect(db_path or get_settings().memory_db, check_same_thread=False)
        self.con.executescript(
            """
            CREATE TABLE IF NOT EXISTS profile (user TEXT, key TEXT, value TEXT, updated TEXT,
                                                PRIMARY KEY (user, key));
            CREATE TABLE IF NOT EXISTS trips (user TEXT, destination TEXT, month TEXT, days INTEGER,
                                              status TEXT, notes TEXT, created TEXT);
            CREATE TABLE IF NOT EXISTS rules (user TEXT, rule TEXT, created TEXT, UNIQUE (user, rule));
            """
        )

    # semantic
    def remember_fact(self, key: str, value: str) -> dict:
        key = key.strip().lower().replace(" ", "_")
        if key not in ALLOWED_FACTS:
            return {"saved": False, "error": f"unknown key '{key}'", "allowed": sorted(ALLOWED_FACTS)}
        old = self.con.execute("SELECT value FROM profile WHERE user=? AND key=?", (self.user, key)).fetchone()
        self.con.execute(
            "INSERT INTO profile VALUES (?,?,?,?) ON CONFLICT(user, key) DO UPDATE SET value=excluded.value, updated=excluded.updated",
            (self.user, key, str(value), _now()),
        )
        self.con.commit()
        return {"saved": True, "key": key, "value": value, "action": "updated" if old else "added"}

    def profile(self) -> dict:
        return dict(self.con.execute("SELECT key, value FROM profile WHERE user=?", (self.user,)).fetchall())

    # episodic
    def log_trip(self, destination: str, month: str = "", days: int = 0, status: str = "planned", notes: str = "") -> dict:
        self.con.execute(
            "INSERT INTO trips VALUES (?,?,?,?,?,?,?)",
            (self.user, destination, month, int(days or 0), status, notes, _now()),
        )
        self.con.commit()
        return {"saved": True, "destination": destination, "status": status}

    def trips(self, limit: int = 10) -> list[dict]:
        rows = self.con.execute(
            "SELECT destination, month, days, status, notes, created FROM trips WHERE user=? ORDER BY rowid DESC LIMIT ?",
            (self.user, limit),
        ).fetchall()
        return [dict(zip(("destination", "month", "days", "status", "notes", "created"), r)) for r in rows]

    # procedural
    def add_rule(self, rule: str) -> dict:
        cur = self.con.execute("INSERT OR IGNORE INTO rules VALUES (?,?,?)", (self.user, rule.strip(), _now()))
        self.con.commit()
        return {"saved": cur.rowcount == 1, "rule": rule}

    def rules(self) -> list[str]:
        return [r[0] for r in self.con.execute("SELECT rule FROM rules WHERE user=?", (self.user,))]

    def recall(self) -> str:
        """A compact block for the system prompt. Empty string for a new user."""
        lines = []
        prof = self.profile()
        if prof:
            lines.append("Known about this user: " + "; ".join(f"{k}={v}" for k, v in sorted(prof.items())))
        trips = self.trips(5)
        if trips:
            lines.append("Past and planned trips: " + "; ".join(
                f"{t['destination']} ({t['month'] or 'month n/a'}, {t['status']}{', ' + t['notes'] if t['notes'] else ''})" for t in trips))
        rules = self.rules()
        if rules:
            lines.append("Planning rules from this user: " + "; ".join(rules))
        return "\n".join(lines)

    def clear(self) -> None:
        for t in ("profile", "trips", "rules"):
            self.con.execute(f"DELETE FROM {t} WHERE user=?", (self.user,))
        self.con.commit()
