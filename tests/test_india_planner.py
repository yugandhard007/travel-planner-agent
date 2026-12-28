from datetime import date
from pathlib import Path

from streamlit.testing.v1 import AppTest


def test_day_trip(toolbox):
    trip = toolbox.estimate_trip_cost("Goa", 1)
    assert trip["rooms"] == trip["stay_per_person"] == trip["nights"] == 0


def test_india_planner():
    page = Path(__file__).resolve().parents[1] / "app/pages/1_India_Planner.py"
    app = AppTest.from_file(str(page), default_timeout=20).run()
    assert not app.exception
    for name in app.selectbox[0].options:
        app.selectbox[0].select(name).run()
        assert not app.exception, name
        assert len(app.metric) == 3
    app.selectbox[0].select("Agra")
    app.number_input[0].set_value(1)
    app.date_input[0].set_value(date(2030, 1, 4))
    app.run()
    assert not app.exception
    assert all("Taj Mahal" not in m.value for m in app.markdown if "**Day 1" in m.value)
