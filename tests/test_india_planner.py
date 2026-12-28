from datetime import date, timedelta
from pathlib import Path

from streamlit.testing.v1 import AppTest


def test_day_trip(toolbox):
    trip = toolbox.estimate_trip_cost("Goa", 1)
    assert trip["rooms"] == trip["stay_per_person"] == trip["nights"] == 0


def test_india_planner():
    page = Path(__file__).resolve().parents[1] / "app/pages/1_India_Planner.py"
    app = AppTest.from_file(str(page), default_timeout=20).run()
    assert not app.exception
    for name in app.selectbox[3].options:
        app.selectbox[3].select(name).run()
        assert not app.exception, name
        assert len(app.metric) == 3
    app.selectbox[3].select("Agra")
    app.number_input[1].set_value(1)
    app.date_input[0].set_value(date.today() + timedelta(days=(4 - date.today().weekday()) % 7))
    app.run()
    assert not app.exception
    assert all("Taj Mahal" not in m.value for m in app.markdown if "**Day 1" in m.value)


def test_group_quotes_and_packing():
    page = Path(__file__).resolve().parents[1] / "app/pages/1_India_Planner.py"
    app = AppTest.from_file(str(page), default_timeout=20).run()
    app.selectbox[3].select("Goa").run()
    app.text_area[0].input("noisy on weekends")
    app.text_area[1].input("weak wifi")
    app.number_input[4].set_value(900)
    app.number_input[5].set_value(1500)
    app.number_input[6].set_value(2800)
    app.run()
    assert not app.exception
    assert any("Lowest entered total: Entire home" in item.value for item in app.info)
    assert {"Earplugs", "Offline maps and saved confirmations"} <= {item.label for item in app.checkbox}
    app.selectbox[1].select("Own room").run()
    assert not app.exception
    assert not any("per bed" in item.label for item in app.number_input)


def test_whole_stay_comparison():
    page = Path(__file__).resolve().parents[1] / "app/pages/1_India_Planner.py"
    app = AppTest.from_file(str(page), default_timeout=20).run()
    app.toggle[0].set_value(True).run()
    app.number_input[4].set_value(3000)
    app.number_input[5].set_value(4000)
    app.number_input[6].set_value(5000)
    app.run()
    assert not app.exception
    assert any("Lowest entered total: Hostel dorm" in item.value for item in app.info)
