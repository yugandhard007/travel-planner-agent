"""Structured destination data in SQLite.

The CSV in data/ is the source of truth; `build_db` loads it into SQLite so the
agent can filter by month, budget, region and interest with plain SQL.
"""

from __future__ import annotations

import csv
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from .config import get_settings

TIERS = ("budget", "mid", "luxury")


@dataclass
class Destination:
    id: str
    name: str
    state: str
    region: str
    lat: float
    lon: float
    tags: list[str]
    best_months: list[int]
    avoid_months: list[int]
    cost: dict[str, int]
    min_days: int
    max_days: int
    nearest_airport: str
    base_from_airport_hrs: float
    score: float = field(default=0.0, compare=False)

    def season(self, month: int) -> str:
        if month in self.best_months:
            return "best"
        if month in self.avoid_months:
            return "avoid"
        return "ok"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "state": self.state,
            "region": self.region,
            "tags": self.tags,
            "best_months": self.best_months,
            "avoid_months": self.avoid_months,
            "daily_cost_inr_per_person": self.cost,
            "recommended_days": f"{self.min_days}-{self.max_days}",
            "nearest_airport": self.nearest_airport,
            "hours_from_airport": self.base_from_airport_hrs,
        }


def _split(s: str) -> list[str]:
    return [x for x in s.split("|") if x]


def build_db(csv_path: Path | None = None, db_path: Path | None = None) -> Path:
    s = get_settings()
    csv_path = csv_path or s.destinations_csv
    db_path = db_path or s.db_path
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path)
    con.executescript(
        """
        DROP TABLE IF EXISTS destinations;
        DROP TABLE IF EXISTS destination_tags;
        DROP TABLE IF EXISTS destination_months;
        CREATE TABLE destinations (
            id TEXT PRIMARY KEY, name TEXT, state TEXT, region TEXT,
            lat REAL, lon REAL,
            cost_budget INTEGER, cost_mid INTEGER, cost_luxury INTEGER,
            min_days INTEGER, max_days INTEGER,
            nearest_airport TEXT, base_from_airport_hrs REAL
        );
        CREATE TABLE destination_tags (dest_id TEXT, tag TEXT);
        CREATE TABLE destination_months (dest_id TEXT, month INTEGER, kind TEXT);
        """
    )
    with open(csv_path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            con.execute(
                "INSERT INTO destinations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    r["id"], r["name"], r["state"], r["region"],
                    float(r["lat"]), float(r["lon"]),
                    int(r["cost_budget_inr"]), int(r["cost_mid_inr"]), int(r["cost_luxury_inr"]),
                    int(r["min_days"]), int(r["max_days"]),
                    r["nearest_airport"], float(r["base_from_airport_hrs"]),
                ),
            )
            con.executemany(
                "INSERT INTO destination_tags VALUES (?,?)",
                [(r["id"], t) for t in _split(r["tags"])],
            )
            con.executemany(
                "INSERT INTO destination_months VALUES (?,?,?)",
                [(r["id"], int(m), "best") for m in _split(r["best_months"])]
                + [(r["id"], int(m), "avoid") for m in _split(r["avoid_months"])],
            )
    con.commit()
    con.close()
    return db_path


class DestinationStore:
    """Read access to the destinations database."""

    def __init__(self, db_path: Path | None = None):
        self.db_path = db_path or get_settings().db_path
        if not Path(self.db_path).exists():
            build_db(db_path=self.db_path)
        self.con = sqlite3.connect(self.db_path, check_same_thread=False)
        self.con.row_factory = sqlite3.Row

    def _load(self, row: sqlite3.Row) -> Destination:
        did = row["id"]
        tags = [r[0] for r in self.con.execute("SELECT tag FROM destination_tags WHERE dest_id=?", (did,))]
        months = self.con.execute("SELECT month, kind FROM destination_months WHERE dest_id=?", (did,)).fetchall()
        return Destination(
            id=did, name=row["name"], state=row["state"], region=row["region"],
            lat=row["lat"], lon=row["lon"], tags=tags,
            best_months=[m for m, k in months if k == "best"],
            avoid_months=[m for m, k in months if k == "avoid"],
            cost={"budget": row["cost_budget"], "mid": row["cost_mid"], "luxury": row["cost_luxury"]},
            min_days=row["min_days"], max_days=row["max_days"],
            nearest_airport=row["nearest_airport"],
            base_from_airport_hrs=row["base_from_airport_hrs"],
        )

    def all(self) -> list[Destination]:
        return [self._load(r) for r in self.con.execute("SELECT * FROM destinations ORDER BY name")]

    def get(self, ref: str) -> Destination | None:
        """Look up by id or (case-insensitive) name prefix."""
        ref = ref.strip().lower()
        row = self.con.execute(
            "SELECT * FROM destinations WHERE lower(id)=? OR lower(name)=? OR lower(name) LIKE ? LIMIT 1",
            (ref, ref, ref + "%"),
        ).fetchone()
        return self._load(row) if row else None

    def all_tags(self) -> list[str]:
        return [r[0] for r in self.con.execute("SELECT DISTINCT tag FROM destination_tags ORDER BY tag")]

    def search(
        self,
        month: int | None = None,
        tags: list[str] | None = None,
        region: str | None = None,
        tier: str = "mid",
        max_daily_budget_inr: int | None = None,
        days: int | None = None,
        exclude: list[str] | None = None,
        limit: int = 5,
    ) -> list[Destination]:
        """Hard filters in SQL, then a transparent score for ranking.

        score = 2 * matched interest tags + 2 if best month (+0 ok month)
                + 1 if the trip length fits the recommended range.
        Destinations to avoid in `month`, over budget, or excluded are dropped.
        """
        if tier not in TIERS:
            tier = "mid"
        sql = "SELECT * FROM destinations d WHERE 1=1"
        args: list = []
        if region:
            sql += " AND lower(region)=?"
            args.append(region.lower())
        if month:
            sql += " AND d.id NOT IN (SELECT dest_id FROM destination_months WHERE kind='avoid' AND month=?)"
            args.append(month)
        if max_daily_budget_inr:
            sql += f" AND cost_{tier} <= ?"
            args.append(max_daily_budget_inr)
        if exclude:
            sql += f" AND d.id NOT IN ({','.join('?' * len(exclude))})"
            args.extend(exclude)
        rows = self.con.execute(sql, args).fetchall()
        wanted = {t.lower() for t in (tags or [])}
        out = []
        for r in rows:
            d = self._load(r)
            matched = len(wanted & set(d.tags))
            if wanted and matched == 0:
                continue
            score = 2.0 * matched
            if month and month in d.best_months:
                score += 2
            if days and d.min_days <= days <= d.max_days + 1:
                score += 1
            d.score = score
            out.append(d)
        out.sort(key=lambda d: (-d.score, d.cost[tier], d.name))
        return out[:limit]
