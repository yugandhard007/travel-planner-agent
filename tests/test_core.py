import math

from travel_planner import costs
from travel_planner.tools import parse_month


def test_parse_month():
    assert parse_month("December") == 12
    assert parse_month("dec") == 12
    assert parse_month("7") == 7
    assert parse_month(13) is None
    assert parse_month("") is None


def test_store_lookup_by_id_and_name(store):
    assert store.get("goa").name == "Goa"
    assert store.get("Alleppey").id == "alleppey"
    assert store.get("atlantis") is None


def test_search_respects_month_budget_and_interest(store):
    out = store.search(month=7, tags=["beach"], tier="mid", max_daily_budget_inr=6000)
    for d in out:
        assert 7 not in d.avoid_months
        assert d.cost["mid"] <= 6000
        assert "beach" in d.tags
    assert "goa" not in [d.id for d in out]  # Goa is an avoid-month in July


def test_cost_rooms_and_buffer(store):
    goa = store.get("goa")
    e = costs.estimate(goa, days=3, travellers=3, tier="budget")
    assert e.rooms == 2
    all_in = goa.cost["budget"]
    stay = 2 * all_in * costs.STAY_SHARE * 2 * 2 / 3  # 2 rooms, 2 nights, 3 people
    daily = all_in * (1 - costs.STAY_SHARE) * 3
    assert math.isclose(e.total_per_person, round((stay + daily) * 1.1, -1), abs_tol=10)


def test_cost_budget_flag(store):
    e = costs.estimate(store.get("andaman"), days=6, travellers=2, tier="luxury", origin="Delhi", budget_per_person=20000)
    assert e.within_budget is False and e.left_per_person < 0
    assert e.travel_mode == "flight"


def test_unknown_origin_warns(toolbox):
    out = toolbox.estimate_trip_cost("goa", 3, origin="Atlantis")
    assert "warning" in out and out["travel_per_person"] == 0


def test_season_alternatives(toolbox):
    out = toolbox.check_season("Manali", "July")
    assert out["verdict"] == "avoid"
    assert out["alternatives_this_month"]


def test_guides_filtered_by_destination(toolbox):
    out = toolbox.search_guides("what to eat", destination="kochi")
    assert out["passages"] and all(p["source"].startswith("kochi#") for p in out["passages"])


def test_hybrid_retrieval_finds_known_fact(index):
    top = [c.id for c in index.search("Where can I see Irrawaddy dolphins?", k=3)]
    assert "puri:highlights" in top


def test_memory_roundtrip(memory):
    assert memory.recall() == ""
    assert memory.remember_fact("home_city", "Pune")["action"] == "added"
    assert memory.remember_fact("home_city", "Mumbai")["action"] == "updated"
    assert memory.remember_fact("shoe_size", "9")["saved"] is False
    memory.log_trip("Hampi", "January", 2, "done", "loved the sunsets")
    memory.add_rule("no early-morning flights")
    text = memory.recall()
    assert "home_city=Mumbai" in text and "Hampi" in text and "early-morning" in text


def test_tool_errors_do_not_raise(toolbox):
    assert "error" in toolbox.call("estimate_trip_cost", {"destination": "goa"})  # missing days
    assert "error" in toolbox.call("nope", {})
