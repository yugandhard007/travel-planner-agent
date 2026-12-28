"""Run with streamlit run app/pages/1_India_Planner.py or use the app sidebar."""
import re
from datetime import date, timedelta

import streamlit as st

from travel_planner.config import get_settings
from travel_planner.costs import ORIGINS, estimate
from travel_planner.db import TIERS, DestinationStore

st.set_page_config(page_title="India trip planner", layout="wide")
st.title("India trip planner")
st.caption("Compare budgets and build a dated trip brief. No account or AI key required.")

store = DestinationStore()
places = {d.name: d for d in store.all()}
a, b, c = st.columns(3)
dest = places[a.selectbox("Destination", sorted(places))]
start = b.date_input("First day", min_value=date.today())
days = c.number_input("Days", 1, 30, min(30, dest.min_days))
a, b, c = st.columns(3)
origin = a.selectbox("From", ["Exclude return travel"] + sorted(x.title() for x in ORIGINS))
origin = origin if origin.lower() in ORIGINS else None
party = b.number_input("Travellers", 1, 50, 2)
budget = c.number_input("Group budget (INR)", min_value=1, value=30000, step=1000)
dates = [start + timedelta(days=i) for i in range(days)]
guide = (get_settings().guides_dir / f"{dest.id}.md").read_text(encoding="utf-8")
sections = dict(part.strip().split("\n", 1) for part in guide.split("## ")[1:])
st.header(f"{dest.name}, {dest.state}")
st.write(sections["Overview"])
season = " · ".join(dict.fromkeys(f"{d:%B}: {dest.season(d.month)}" for d in dates))
st.write(season)
warnings = []
if any(dest.season(d.month) == "avoid" for d in dates):
    warnings.append("The guide advises avoiding part of this trip. Consider " +
                    ", ".join(date(2026, m, 1).strftime("%B") for m in dest.best_months) + ".")
if not dest.min_days <= days <= dest.max_days:
    warnings.append(f"The guide suggests {dest.min_days}–{dest.max_days} days here.")
if not origin:
    warnings.append("Return travel excluded. Keep a separate travel allowance.")
for warning in warnings:
    st.warning(warning)

st.subheader("Compare group costs")
quotes = {t: estimate(dest, days, party, t, origin) for t in TIERS}
for col, (tier, q) in zip(st.columns(3), quotes.items()):
    col.metric(tier.title(), f"₹{q.total_group:,}", f"₹{budget-q.total_group:+,} vs budget")
tier = st.radio("Use in trip brief", TIERS, index=1, horizontal=True)
q = quotes[tier]
scope = f"Return from {origin} by {q.travel_mode}" if origin else "Return travel excluded"
items = {"Stay": q.stay_per_person, "Meals, local travel and entry": q.daily_per_person,
         scope: q.travel_per_person, "10% buffer": q.buffer_per_person}
detail = " · ".join(f"{k} ₹{v:,}" for k, v in items.items())
st.write(f"**₹{q.total_per_person:,} per person** · {days-1} nights · {q.rooms} rooms")
st.caption(detail)
note = "Rounded estimates using local data and twin sharing. Confirm prices, permits, closures and travel times before booking."
st.caption(note)
lines = [f"# {dest.name} | {start:%d %b %Y} – {dates[-1]:%d %b %Y}",
         f"{party} travellers · {days-1} nights · {q.rooms} rooms · {tier}", season, *warnings,
         f"Group budget ₹{budget:,} · Estimate ₹{q.total_group:,} · Balance ₹{budget-q.total_group:+,}",
         f"Per person ₹{q.total_per_person:,} · {detail}", note, "## Daily plan"]
st.subheader("Daily plan")
st.caption("One main activity per day. Review date-sensitive options separately.")
options = [x[2:] for x in sections["Highlights"].splitlines() if x.startswith("- ")]
conditional = re.compile(r"permit|closed|season|monsoon|overnight|winter|summer|week|saturday|sunday|wednesday|\d+ (?:to \d+ )?days|january|february|march|april|may |june|july|august|september|october|november|december", re.I)
pending = [x for x in options if conditional.search(x)]
pool = [x for x in options if x not in pending]
preferred = st.multiselect("Prioritise highlights", pool, key=f"pick_{dest.id}")
pool = preferred + [x for x in pool if x not in preferred]
for i, day in enumerate(dates):
    label = f"Day {i+1} · {day:%a %d %b}"
    activity = pool[i] if i < len(pool) else "Flexible time for rest or local exploration."
    if day.weekday() != 4 and pending and pending[0].startswith("Taj Mahal") and "closed on Fridays" in pending[0]:
        activity = pending.pop(0)
        pool.insert(i, activity)
    st.markdown(f"**{label}**  \n{activity}")
    lines.append(f"**{label}** — {activity}")
if pending:
    st.markdown("**Check dates and access before adding**")
    lines.append("## Check dates and access before adding")
    for text in pending:
        st.write("- " + text)
        lines.append("- " + text)
for heading in ("Getting around", "Food", "Tips"):
    st.subheader(heading)
    st.write(sections[heading])
    lines.extend(["## " + heading, sections[heading]])
source = f"Sources: data/guides/{dest.id}.md · data/destinations.csv · travel_planner/costs.py"
st.caption(source)
lines.append(source)
st.download_button("Download trip brief", "\n\n".join(lines), f"{dest.id}-{start}.md", "text/markdown")
store.con.close()
