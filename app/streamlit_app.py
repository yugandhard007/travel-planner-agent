"""Streamlit demo.

    streamlit run app/streamlit_app.py

Tab 1 "Chat" needs an LLM key (OPENAI_API_KEY or TP_LLM_API_KEY).
Tab 2 "Explore" works offline: filters, season check and cost estimate.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import streamlit as st

from travel_planner.db import TIERS, DestinationStore
from travel_planner.memory import Memory
from travel_planner.rag import GuideIndex
from travel_planner.tools import Toolbox, month_name

st.set_page_config(page_title="Travel Planner Agent", page_icon="🧭", layout="wide")


@st.cache_resource
def resources():
    return DestinationStore(), GuideIndex()


store, index = resources()

# Keep private data out of the shared resource cache and the CLI database.
if "chat_memory" not in st.session_state:
    st.session_state.pop("agent", None)
    st.session_state.pop("agent_user", None)
    st.session_state["msgs"] = []
    st.session_state["chat_memory"] = Memory(db_path=Path(":memory:"))
memory = st.session_state["chat_memory"]

with st.sidebar:
    st.header("Travel Planner Agent")
    st.caption("Chat memory lasts only in this session. New chat keeps preferences. Forget me clears chat and memory.")
    st.subheader("What I remember")
    st.caption(memory.recall() or "Nothing yet. Tell me your home city, budget or diet.")
    c1, c2 = st.columns(2)
    if c1.button("New chat"):
        st.session_state.pop("agent", None)
        st.session_state["msgs"] = []
    if c2.button("Forget me"):
        memory.clear()
        st.session_state.pop("agent", None)
        st.session_state["msgs"] = []
        st.rerun()
    st.divider()
    st.caption(f"{len(store.all())} destinations · {index.col.count()} guide chunks · hybrid retrieval")

chat_tab, explore_tab = st.tabs(["Chat", "Explore (no LLM)"])

with chat_tab:
    has_key = bool(os.getenv("OPENAI_API_KEY") or os.getenv("TP_LLM_API_KEY"))
    if not has_key:
        st.info("Set OPENAI_API_KEY (or TP_LLM_API_KEY + TP_LLM_BASE_URL for another provider) to chat. The Explore tab works without a key.")
    else:
        from travel_planner.agent import TravelAgent

        if "agent" not in st.session_state:
            st.session_state["agent"] = TravelAgent(store=store, index=index, memory=memory)
            st.session_state.setdefault("msgs", [])
        for m in st.session_state["msgs"]:
            with st.chat_message(m["role"]):
                st.markdown(m["content"])
                if m.get("steps"):
                    with st.expander(f"{len(m['steps'])} tool calls"):
                        for s in m["steps"]:
                            st.markdown(f"**{s['tool']}** `{json.dumps(s['args'], ensure_ascii=False)}` · {s['ms']} ms")
                            st.json(s["result"], expanded=False)
        examples = ["We are 4 friends from Pune with ₹15,000 each. Goa for 4 days in December?",
                    "Is Manali a good idea in July?", "What should we do in Hampi over 2 days?"]
        prompt = st.chat_input("Ask about a trip in India")
        cols = st.columns(len(examples))
        for c, ex in zip(cols, examples):
            if c.button(ex, use_container_width=True):
                prompt = ex
        if prompt:
            st.session_state["msgs"].append({"role": "user", "content": prompt})
            with st.spinner("Planning..."):
                res = st.session_state["agent"].chat(prompt)
            st.session_state["msgs"].append({
                "role": "assistant", "content": res.answer,
                "steps": [{"tool": s.tool, "args": s.args, "result": s.result, "ms": s.ms} for s in res.steps],
            })
            st.rerun()

with explore_tab:
    tb = Toolbox(store, index, memory)
    c1, c2, c3, c4 = st.columns(4)
    month = c1.selectbox("Month", list(range(1, 13)), format_func=month_name, index=11)
    tags = c2.multiselect("Interests", store.all_tags(), default=["beach"])
    tier = c3.selectbox("Style", TIERS, index=1)
    budget = c4.number_input("Max ₹ per person per day (0 = any)", 0, 50000, 0, step=500)
    c5, c6, c7 = st.columns(3)
    days = c5.slider("Days", 1, 10, 4)
    travellers = c6.slider("Travellers", 1, 10, 2)
    origin = c7.selectbox("From", ["", "Pune", "Mumbai", "Bengaluru", "Delhi", "Chennai", "Hyderabad", "Kolkata", "Ahmedabad"])
    out = tb.search_destinations(month=month, interests=tags, tier=tier, max_daily_budget_inr=budget or None, days=days, limit=6)
    if not out["results"]:
        st.warning(out["note"])
    for r in out["results"]:
        est = tb.estimate_trip_cost(r["id"], days, travellers, tier, origin or None)
        with st.container(border=True):
            a, b = st.columns([3, 1])
            a.markdown(f"**{r['name']}**, {r['state']} · season: `{r['season']}` · {', '.join(r['tags'])}")
            b.metric("Est. per person", f"₹{est['total_per_person']:,}")
            top = index.search(f"best things to do in {r['name']}", k=1, destination=r["id"], section="Highlights")
            if top:
                st.caption(top[0].text.split("\n", 1)[1][:300] + " …")
