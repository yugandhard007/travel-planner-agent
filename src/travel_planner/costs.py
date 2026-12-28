"""Deterministic trip-cost maths. The LLM never does arithmetic itself.

Model (per person, INR):
    stay      = ceil(travellers / 2) rooms * room_rate * nights / travellers
    daily     = food + local transport + entry fees per day * days
    transport = return travel from the origin, by distance band and mode
    buffer    = 10% of the subtotal for surprises

`daily_cost` in the dataset is an all-in per-person figure (stay share for a
twin room + food + local travel), so here it is split 45% stay / 55% the rest
to show a readable breakdown. All figures are planning estimates.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

from .db import Destination

# Rough origin coordinates for return-travel estimates
ORIGINS = {
    "bengaluru": (12.9716, 77.5946), "bangalore": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777), "delhi": (28.6139, 77.2090), "new delhi": (28.6139, 77.2090),
    "pune": (18.5204, 73.8567), "chennai": (13.0827, 80.2707), "hyderabad": (17.3850, 78.4867),
    "kolkata": (22.5726, 88.3639), "ahmedabad": (23.0225, 72.5714), "kochi": (9.9312, 76.2673),
    "jaipur": (26.9124, 75.7873), "lucknow": (26.8467, 80.9462), "chandigarh": (30.7333, 76.7794),
}

STAY_SHARE = 0.45


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def return_travel_inr(distance_km: float, tier: str) -> tuple[int, str]:
    """Return-trip fare per person by distance band. Coarse 2026 planning figures."""
    if distance_km < 60:
        return 0, "local"
    if distance_km < 400:
        fare, mode = 2 * (300 + 2.0 * distance_km), "bus/train"
    elif distance_km < 900 and tier == "budget":
        fare, mode = 2 * (400 + 1.5 * distance_km), "overnight train"
    else:
        fare, mode = 2 * (2500 + 3.0 * distance_km), "flight"
    if tier == "luxury":
        fare *= 1.8
    return int(round(fare, -2)), mode


@dataclass
class CostEstimate:
    destination: str
    travellers: int
    days: int
    tier: str
    origin: str | None
    distance_km: int | None
    travel_mode: str | None
    rooms: int
    stay_per_person: int
    daily_per_person: int
    travel_per_person: int
    buffer_per_person: int
    total_per_person: int
    total_group: int
    budget_per_person: int | None = None
    within_budget: bool | None = None
    left_per_person: int | None = None

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None}


def estimate(
    dest: Destination,
    days: int,
    travellers: int = 2,
    tier: str = "mid",
    origin: str | None = None,
    budget_per_person: int | None = None,
) -> CostEstimate:
    days = max(1, int(days))
    travellers = max(1, int(travellers))
    tier = tier if tier in dest.cost else "mid"
    nights = days - 1
    all_in = dest.cost[tier]
    rooms = math.ceil(travellers / 2) if nights else 0
    room_rate = all_in * STAY_SHARE * 2  # a twin room shared by two
    stay = rooms * room_rate * nights / travellers
    daily = all_in * (1 - STAY_SHARE) * days

    travel, mode, dist = 0, None, None
    if origin:
        o = ORIGINS.get(origin.strip().lower())
        if o:
            dist = haversine_km(o, (dest.lat, dest.lon))
            travel, mode = return_travel_inr(dist, tier)
    subtotal = stay + daily + travel
    buffer = 0.10 * subtotal
    total = int(round(subtotal + buffer, -1))
    est = CostEstimate(
        destination=dest.name, travellers=travellers, days=days, tier=tier,
        origin=origin, distance_km=int(dist) if dist is not None else None, travel_mode=mode,
        rooms=rooms, stay_per_person=int(round(stay, -1)), daily_per_person=int(round(daily, -1)),
        travel_per_person=int(travel), buffer_per_person=int(round(buffer, -1)),
        total_per_person=total, total_group=total * travellers,
    )
    if budget_per_person:
        est.budget_per_person = int(budget_per_person)
        est.within_budget = total <= budget_per_person
        est.left_per_person = int(budget_per_person - total)
    return est
