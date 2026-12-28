from pathlib import Path
from types import SimpleNamespace

from streamlit.testing.v1 import AppTest
from travel_planner import rag
from travel_planner.memory import Memory


def test_browser_memory_is_private(monkeypatch):
    for name in ("OPENAI_API_KEY", "TP_LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(rag, "GuideIndex", lambda: SimpleNamespace(
        col=SimpleNamespace(count=lambda: 0), search=lambda *args, **kwargs: []))
    page = Path(__file__).resolve().parents[1] / "app/streamlit_app.py"

    def visit():
        app = AppTest.from_file(str(page), default_timeout=20)
        app.session_state["msgs"] = [{"role": "user", "content": "legacy"}]
        app.session_state["agent"] = "legacy"
        app.run()
        assert not app.exception and not app.text_input
        assert not app.session_state["msgs"] and "agent" not in app.session_state
        return app

    first, second = visit(), visit()
    a, b = first.session_state["chat_memory"], second.session_state["chat_memory"]
    assert isinstance(a, Memory) and a.con.execute("PRAGMA database_list").fetchone()[2] == ""
    a.remember_fact("home_city", "Pune")
    a.add_rule("Rest on Sunday")
    a.log_trip("Goa")
    b.remember_fact("home_city", "Kochi")
    second.run()
    assert "Pune" not in str([x.value for x in second.caption])
    assert not b.rules() and not b.trips()
    first.button[0].click().run()
    assert not first.exception and "Pune" in first.session_state["chat_memory"].recall()
    first.session_state["msgs"] = [{"role": "user", "content": "private"}]
    first.session_state["agent"] = "cached"
    first.button[1].click().run()
    assert not first.exception
    assert not first.session_state["msgs"] and "agent" not in first.session_state
    assert not a.profile() and not a.rules() and not a.trips()
    assert b.profile() == {"home_city": "Kochi"}
