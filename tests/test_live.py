from datetime import date, timedelta, datetime
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from streamlit.testing.v1 import AppTest
from travel_planner import live

DATES = [date.today() + timedelta(days=i) for i in range(3)]


def test_forecast(store, monkeypatch):
    def reply(url):
        assert "timezone=Asia%2FKolkata" in url
        return {"daily": {"time": [d.isoformat() for d in DATES],
                          "temperature_2m_min": [1, None, 5], "temperature_2m_max": [15]*3,
                          "precipitation_probability_max": [80, 0, 10]}}
    monkeypatch.setattr(live, "fetch", reply)
    data = live.forecast(store.get("goa"), DATES[:2])
    assert len(data) == 1 and data[0]["Peak rain chance %"] == 80


def test_directions(store):
    urls = live.maps(store.get("goa"), "New Delhi")
    assert parse_qs(urlsplit(urls["Directions"]).query)["origin"] == ["New Delhi, India"]
    assert "Directions" not in live.maps(store.get("goa"))


def test_provider(store, monkeypatch):
    def reply(action, payload):
        if action == "search":
            assert payload["checkout"] == DATES[-1].isoformat()
            assert payload["guests"] == {"number_of_adults": 4, "number_of_rooms": 2}
            row = dict(id=45, price={"total": {"booker_currency": 4300}}, currency={"booker": "INR"}, url="https://www.booking.com/hotel/in/example")
            return [row, dict(row, currency={"booker": "USD"}), dict(row, url="https://booking.com.invalid/")]
        if action == "details":
            return [{"id": 45, "name": {"en-gb": "Example"}}]
        return [{"id": 45, "reviews": [{"negative": "noise", "text_meets_guidelines": True},
                                        {"negative": "skip", "text_meets_guidelines": False}]}]
    monkeypatch.setattr(live, "demand", reply)
    offers = live.stays(store.get("goa"), DATES, 4, 2)
    assert len(offers) == 1 and offers[0]["name"] == "Example"
    assert live.review_signals(45) == ["noise"]


def test_expiry():
    fake = SimpleNamespace(session_state={"slot": (1, datetime.now(live.IST)-timedelta(minutes=11), 42)},
                           caption=lambda msg: None)
    assert live.lookup(fake, "slot", 1, False, None, 10) is None
    assert live.lookup(fake, "slot", 2, False, None, 60) is None


def test_live_ui(monkeypatch):
    page = Path(__file__).resolve().parents[1] / "app/pages/1_India_Planner.py"
    monkeypatch.setattr(live, "enabled", lambda: True)
    monkeypatch.setattr(live, "forecast", lambda p, d: [{"Date": str(d[0]), "Peak rain chance %": 90, "Low °C": 4}])
    monkeypatch.setattr(live, "stays", lambda *a: [{"name": "Sample", "total": 1300, "url": "https://www.booking.com/", "id": 1}])
    app = AppTest.from_file(str(page), default_timeout=20).run()
    app.button[0].click().run()
    assert {"Warm layer", "Rain cover and spare dry bag"} <= {x.label for x in app.checkbox}
    app.checkbox[0].check().run()
    next(x for x in app.button if x.label == "Find available stays").click().run()
    assert any("₹1,300.00" in x.value and "balance" in x.value for x in app.text)
    def offline(*args):
        raise TimeoutError
    monkeypatch.setattr(live, "forecast", offline)
    app.button[0].click().run()
    assert not app.exception and any("Retry later" in x.value for x in app.warning)
