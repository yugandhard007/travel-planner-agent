"""Run with streamlit run app/pages/1_India_Planner.py or use the app sidebar."""
import re
from math import ceil
from datetime import date, datetime, timedelta
import json
from travel_planner import live

import streamlit as st

from travel_planner.config import get_settings
from travel_planner.costs import ORIGINS, STAY_SHARE, estimate
from travel_planner.db import TIERS, DestinationStore

st.set_page_config(page_title="India trip planner", layout="wide")
st.title("India trip planner")
st.caption("Compare budgets and build a dated trip brief. No account or AI key required.")

store = DestinationStore()
places = {d.name: d for d in store.all()}

themes = {
    "Adventure": "adventure trekking rafting diving bouldering snorkeling cycling",
    "Beach & downtime": "beach relaxation islands backwaters",
    "Food & culture": "food culture heritage history art temples",
    "Nightlife & music": "nightlife music",
    "Hills & nature": "mountains hills nature waterfalls views tea",
    "Spiritual retreat": "spiritual yoga monasteries temples",
    "Romantic break": "romantic lakes houseboat relaxation",
    "Workation": "city coffee relaxation",
}
profiles = {
    "Friends": ("Adventure", "Keep one shared highlight and a flexible block for different interests. Agree on a meeting point and how to get back."),
    "Solo": ("Food & culture", "Pick a central base with staffed check-in and a simple return route."),
    "Couple": ("Romantic break", "Keep a slow evening free and check room privacy and check-in policies."),
    "Family": ("Hills & nature", "Plan rest breaks. Confirm child policies, bed sizes, lift access and meal options."),
    "Colleagues": ("Workation", "Protect meeting time. Confirm itemised invoices, individual beds and reliable backup power."),
}
st.subheader("1 · Who is going and why?")
a, b, c = st.columns(3)
group = a.selectbox("Travelling with", list(profiles))
party = b.number_input("Travellers", 1, 50, {"Friends": 4, "Solo": 1, "Family": 4}.get(group, 2), key="party"+group)
privacy = c.selectbox("Room preference", ["Shared dorm OK", "Private twin rooms", "Own room", "Entire home"],
                      index={"Friends": 0, "Solo": 0, "Colleagues": 2}.get(group, 1), key="room"+group)
interests = st.multiselect("What should this trip feel like?", list(themes), [profiles[group][0]], key="style"+group)
st.caption(profiles[group][1])
a, b, c, e = st.columns(4)
start = a.date_input("First day", min_value=date.today())
days = b.number_input("Days", 1, 30, 3)
origin = c.selectbox("From", ["Exclude return travel"] + sorted(x.title() for x in ORIGINS))
origin = origin if origin.lower() in ORIGINS else None
budget = e.number_input("Group budget (INR)", min_value=1, value=30000, step=1000)
dates = [start + timedelta(days=i) for i in range(days)]
st.caption("Shortlist based on destination tags, all travel months, trip length and a budget-tier twin-share estimate. " +
           ("Includes estimated return travel." if origin else "Excludes travel to and from the destination."))
ranked = []
for place in places.values():
    if any(place.season(d.month) == "avoid" for d in dates):
        continue
    matches = [t for t in interests if set(themes[t].split()).intersection(place.tags)]
    if interests and not matches:
        continue
    price = estimate(place, days, party, "budget", origin).total_group
    score = (price <= budget, len(matches), place.min_days <= days <= place.max_days,
             all(place.season(d.month) == "best" for d in dates), -price)
    ranked.append((score, place.name, price, matches))
ranked.sort(reverse=True)
if ranked:
    for col, (_, name, price, matches) in zip(st.columns(3), ranked):
        col.markdown(f"**{name}** · ₹{price:,}")
        col.caption((", ".join(matches) or "Open choice") + (f" · ₹{price-budget:,} over" if price > budget else " · within estimate"))
else:
    st.info("No seasonal match. Change dates or interests, or review a destination manually.")
names = [entry[1] for entry in ranked]
dest = places[st.selectbox("Choose a destination", names + sorted(set(places) - set(names)))]
guide = (get_settings().guides_dir / f"{dest.id}.md").read_text(encoding="utf-8")
sections = dict(part.strip().split("\n", 1) for part in guide.split("## ")[1:])
st.header(f"{dest.name}, {dest.state}")
st.write(sections["Overview"])
trip_key = (dest.id, start, days)
links = live.maps(dest, origin)
st.markdown("Google Maps · " + " · ".join(f"[{k}]({v})" for k, v in links.items()))
st.caption("Map links open external searches. Directions may include road segments only.")
weather = []
today = datetime.now(live.IST).date()
st.subheader("Forecast for your dates")
if start > today + timedelta(days=15) or dates[-1] < today:
    st.info("Outside the 16-day forecast window. The seasonal guidance below is historical, not a forecast.")
else:
    st.caption("Sends the destination coordinates to Open-Meteo. Free endpoint for non-commercial use only. Commercial hosts must configure OPEN_METEO_API_KEY.")
    weather = live.lookup(st, "weather_snapshot", trip_key, st.button("Check forecast"),
                          lambda: live.forecast(dest, dates), 60)
    if weather is not None:
        st.markdown("[Weather data by Open-Meteo](https://open-meteo.com/) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)")
        if weather:
            st.dataframe(weather, hide_index=True)
        if len(weather) < days:
            st.info(f"Forecast available for {len(weather)} of {days} days. No values are assumed for missing dates.")
    weather = weather or []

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

st.subheader("Compare standard twin-share costs before extras")
quotes = {t: estimate(dest, days, party, t, origin) for t in TIERS}
for col, (tier, q) in zip(st.columns(3), quotes.items()):
    col.metric(tier.title(), f"₹{q.total_group:,}", f"{budget-q.total_group:+,} INR left")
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
         f"Per person ₹{q.total_per_person:,} · {detail}", note]
st.subheader("2 · Where to stay")
nights = days - 1
allowance = st.number_input("Extra activities for the group (INR, beyond routine entry fees)", min_value=0, step=500)
room_options = {
    "Hostel dorm (e.g. Zostel)": (party, "bed", "Social and flexible. Check age rules, lockers, quiet hours and whether beds are together."),
    "Lodge or hotel": (party if privacy == "Own room" else ceil(party / 2), "room", "Check the actual bed layout, taxes, bathroom, cancellation terms and distance to your activities."),
    "Entire home (e.g. Airbnb)": (1, "home", "Useful for shared meals and common space. Confirm guest capacity, separate beds, house rules, cleaning fees and check-in."),
}
choice = {"Shared dorm OK": "Hostel dorm (e.g. Zostel)", "Entire home": "Entire home (e.g. Airbnb)"}.get(privacy, "Lodge or hotel")
if privacy == "Shared dorm OK" and group == "Family":
    choice = "Lodge or hotel"
if group == "Friends" and party >= 4 and privacy == "Shared dorm OK":
    choice = "Entire home (e.g. Airbnb)"
daily = dest.cost[tier] * (1 - STAY_SHARE) * party * days
fixed = daily + q.travel_per_person * party + allowance
room_cap = int(budget / 1.10 - fixed)
lines.extend(["## Stay comparison", f"{group} · {privacy} · {', '.join(interests)}", profiles[group][1],
              f"Extra activities ₹{allowance:,} · 10% reserve included in comparisons"])
partner_notes = ""
if nights:
    with st.expander("Live availability · Booking.com"):
        if not live.enabled():
            st.info("Partner access is not configured. Use the platform links and quote comparison instead.")
        else:
            st.caption("India-based desktop search for adults only, within 10 km of the destination centre. Shares dates, coordinates and occupancy. Confirm bed layout, cancellation and final fees on Booking.com. Links may earn affiliate commission.")
            rooms = st.number_input("Rooms requested", 1, party, party if privacy == "Own room" else ceil(party/2))
            approved = st.checkbox("All guests are adults and I am booking from India", key=f"adults-{party}-{group}")
            search_id = (trip_key, party, rooms)
            if approved:
                results = live.lookup(st, "stay_snapshot", search_id, st.button("Find available stays"),
                                      lambda: live.stays(dest, dates, party, rooms), 10)
                if results == []:
                    st.info("No usable INR quotes returned. Check the booking platform directly.")
                if results:
                    st.caption("Up to five lowest totals in the first ten results. The trip calculation adds your daily costs, return estimate if selected, extras and 10% reserve.")
                    for offer in results:
                        full = ceil((fixed + offer["total"]) * 1.10 - 1e-7)
                        st.text(f"{offer['name']} · stay ₹{offer['total']:,.2f} · trip ₹{full:,} · balance ₹{budget-full:+,}")
                        st.link_button("Check property " + str(offer["id"]), offer["url"])
                    selected = st.selectbox("Check review themes", results, format_func=lambda o: o["name"])
                    review_id = (search_id, selected["id"])
                    notes = live.lookup(st, "review_snapshot", review_id, st.button("Check guest feedback"),
                                        lambda: live.review_signals(selected["id"]), 10)
                    if notes is not None:
                        st.caption(f"{len(notes)} English comments with concerns in this sample. Keyword matches are prompts to check, not verified conditions.")
                        partner_notes = " ".join(notes)

if nights:
    st.write(f"**Compare {choice} first.** {room_options[choice][2]}")
    if room_cap <= 0:
        st.warning("The budget is used up before lodging. Reduce extras, change tier or shorten the trip.")
    st.caption("Include mandatory taxes and fees. Blank means no quote. The comparison replaces the standard stay estimate. Confirm occupancy and eligibility before relying on a quote.")
    offers = []
    whole = st.toggle("Enter checkout totals for the whole group and stay instead of nightly rates")
    platforms = ["Direct or other", "Goibibo", "MakeMyTrip", "Airbnb", "Zostel", "Booking.com", "Agoda", "Hostelworld", "The Hosteller", "Google Hotels"]
    for kind, (units, unit, advice) in room_options.items():
        if unit == "bed" and privacy != "Shared dorm OK":
            continue
        if unit == "home" and (privacy == "Own room" or party == 1):
            continue
        ceiling = max(0, room_cap // (nights * units))
        desc = f"{kind} · {units} × {unit} · ceiling ₹{ceiling:,} per {unit} per night"
        st.markdown("**" + desc + "**")
        st.caption(advice)
        lines.extend([desc, advice])
        quote_id = f"{dest.id}-{unit}-{start}-{days}-{party}-{units}-{whole}"
        platform = st.selectbox(f"Source for {kind}", platforms, key="source"+quote_id)
        rate = st.number_input(f"Checkout total INR for {kind}" if whole else f"Quoted INR per {unit} per night",
                               min_value=1, value=None, key=quote_id+platform)
        if rate:
            total = ceil((fixed + (rate if whole else rate * units * nights)) * 1.10 - 1e-7)
            offers.append((total, kind + " via " + platform))
            line = f"{kind} via {platform}: ₹{total:,} total · ₹{total/party:,.0f} each · ₹{budget-total:+,} remaining"
            st.write(line)
            lines.append(line)
    if offers:
        total, best = min(offers)
        result = f"Lowest entered total: {best} · ₹{total:,}" + (" (over budget)" if total > budget else "")
        st.info(result)
        lines.append(result)
else:
    st.info(f"Day trip. No stay required. Including extras and reserve: ₹{fixed * 1.10:,.0f}.")
    lines.append("Day trip including extras and reserve: ₹{:,.0f}".format(fixed * 1.10))
st.markdown("[Compare hostel beds](https://www.zostel.com/) · [Compare entire homes](https://www.airbnb.co.in/) · [Train search](https://www.irctc.co.in/) · [Weather](https://mausam.imd.gov.in/)")
st.subheader("3 · Daily plan")
lines.append("## Daily plan")

st.caption("One main activity per day. Review date-sensitive options separately.")
options = [x[2:] for x in sections["Highlights"].splitlines() if x.startswith("- ")]
conditional = re.compile(r"permit|closed|season|monsoon|overnight|winter|summer|week|saturday|sunday|wednesday|\d+ (?:to \d+ )?days|january|february|march|april|may |june|july|august|september|october|november|december", re.I)
pending = [x for x in options if conditional.search(x)]
pool = [x for x in options if x not in pending]
keywords = {"Adventure": "trek|raft|hike|climb|diving|kayak|safari|sport", "Food & culture": "food|market|fort|museum|palace|temple|church", "Beach & downtime": "beach|lake|boat", "Nightlife & music": "night|music|club", "Hills & nature": "hill|peak|valley|falls|garden|forest", "Spiritual retreat": "temple|yoga|monastery|ashram", "Romantic break": "sunset|boat|garden"}
pool.sort(key=lambda x: -sum(bool(re.search(keywords[t], x, re.I)) for t in interests if t in keywords))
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
st.subheader("4 · What to carry")
st.caption("Optional: paste short, non-sensitive notes. Suggestions use keyword matching, separate from optional partner feedback. Raw notes stay out of the download.")
reviews = st.text_area("Recent reviews of the place you are considering", key="review"+dest.id)
history = st.text_area("Lessons from previous trips, e.g. noisy dorm, wet clothes, weak Wi-Fi")
packing = {"ID, booking details, charger and reusable bottle": "Essentials"}
if "beach" in dest.tags or "islands" in dest.tags:
    packing["Quick-dry towel and waterproof pouch"] = "Coastal trip"
if "mountains" in dest.tags or "hills" in dest.tags:
    packing["Layering jacket and shoes with grip"] = "Hills and changing temperatures"
if "Adventure" in interests:
    packing["Daypack and spare socks"] = "Adventure · confirm required equipment with the operator"
if "Workation" in interests or group == "Colleagues":
    packing["Laptop charger and backup hotspot"] = "Work setup · confirm Wi-Fi in the room"
if nights and privacy == "Shared dorm OK":
    packing["Earplugs, eye mask and locker-compatible lock"] = "If sharing a dorm"
signals = {
    "noise|noisy|loud|snoring": "Earplugs",
    "rain|wet|monsoon": "Rain cover and spare dry bag",
    "cold|heater|heating": "Warm layer",
    "mosquito|insects": "Insect repellent",
    "stairs|uphill|steep|luggage": "Light backpack instead of heavy luggage",
    "wifi|wi-fi|network|signal": "Offline maps and saved confirmations",
    "towel": "Travel towel",
    "socket|charging|power cut": "Power bank and charging cable",
}
with st.expander("Remember packing preferences across trips"):
    st.caption("Choose recurring concerns. Save the file on your device and import it on your next trip. No names or review text are saved.")
    uploaded = st.file_uploader("Import preferences", type=["json"])
    saved = []
    if uploaded is not None:
        try:
            if uploaded.size > 4096:
                raise ValueError
            choices = json.loads(uploaded.getvalue())
            if not isinstance(choices, list) or not all(isinstance(x, str) and x in signals.values() for x in choices):
                raise ValueError
            saved = sorted(set(choices))
        except (ValueError, RecursionError):
            st.warning("Choose a small JSON preferences file exported by this planner.")
    recurring = st.multiselect("Always pack", list(signals.values()), default=saved, key="recurring"+str(saved))
    st.download_button("Save preferences", json.dumps(recurring), "packing-preferences.json", "application/json")
    for item in recurring:
        packing[item] = "Saved preference"
if any(row["Peak rain chance %"] >= 50 for row in weather):
    packing["Rain cover and spare dry bag"] = "Open-Meteo · peak rain probability at least 50% on a forecast day"
if any(row["Low °C"] < 12 for row in weather):
    packing["Warm layer"] = "Open-Meteo · forecast low below 12°C"
if weather:
    lines.append("Weather-based suggestions from [Open-Meteo](https://open-meteo.com/) · CC BY 4.0 · refresh before departure")
for label, notes in [("Booking.com guest feedback", partner_notes), ("Your review excerpts", reviews), ("Your trip history", history)]:
    for pattern, item in signals.items():
        if re.search(pattern, notes, re.I):
            packing[item] = label + " · check whether this still applies"
lines.append("## Packing checklist")
for item, reason in packing.items():
    st.checkbox(item, help=reason, key=f"{dest.id}-{start}-{item}")
    st.caption(reason)
    lines.append(f"- [ ] {item} ({reason})")

st.subheader("5 · Check the stay before paying")
st.caption("Property-specific review examples checked 28 Dec 2026. They may be outdated and do not apply to every property.")
examples = {
    "goa": ("Goibibo · City Pride, Panjim", "A guest mentioned locker fees and phone noise. Ask about storage, eligibility and quiet hours. Consider earplugs.", "https://www.goibibo.com/hotels/city-pride-rooms-dormitory-panjim-hotel-in-goa-4328800663116033808/"),
    "rishikesh": ("MakeMyTrip · Urban Loft", "A guest described an uphill approach. Ask about drop-off access and pack light.", "https://www.makemytrip.com/hotels/urban_loft_hostel_rishikesh-details-rishikesh.html"),
    "munnar": ("Goibibo · Michael Holidays", "One guest described a steep approach. Verify the final stretch with your driver.", "https://www.goibibo.com/hotels/michael-holidays-hotel-in-munnar-7015317211257093809/"),
    "udaipur": ("Goibibo · White Poppy", "A guest mentioned stairs for water access. Check floor access and carry a bottle.", "https://www.goibibo.com/hotels/white-poppy-lake-side-hostel-hotel-in-udaipur-5228218232008735247/"),
    "andaman": ("MakeMyTrip · Ocean Blue, Havelock", "One guest reported Wi-Fi access at reception. Save offline maps and confirm room connectivity.", "https://www.makemytrip.com/hotels/the_ocean_blue_resort-details-swaraj_dweep_havelock.html"),
    "kochi": ("Booking.com · Zostel Kochi", "The guest summary mentions mosquitoes. Consider repellent and check screens.", "https://www.booking.com/hotel/in/zostel-kochi.en-gb.html"),
}
if dest.id == "mumbai":
    st.markdown("**Compare one address: Nap Manor, Santacruz East** · Check age eligibility, dorm size, arrival time and cancellation rules on each platform.")
    st.markdown("[Goibibo](https://www.goibibo.com/hotels/nap-manor-hostels-hotel-in-mumbai-4157067264483279219/) · [MakeMyTrip](https://www.makemytrip.com/hotels/nap_manor_hostels-details-mumbai.html) · [Hostelworld](https://www.hostelworld.com/hostels/p/307015/nap-manor-hostel/) · [Booking.com](https://www.booking.com/hotel/in/nap-manor-hostels.html) · [Agoda reviews](https://www.agoda.com/en-in/nap-manor-hostels/reviews/mumbai-in.html)")
elif dest.id in examples:
    label, advice, url = examples[dest.id]
    example = f"[{label}]({url}) · {advice}"
    st.markdown(example)
    lines.append(example)
else:
    st.caption("No curated review example here. Use the review box above for the property you choose.")
check = "Match the exact address, dates, beds, guest count, meals, taxes, fees and cancellation cutoff. Check the newest low ratings, night transport and the walk from the drop-off."
st.write(check)
lines.extend(["## Before paying", check])
st.markdown("[Google Hotels](https://www.google.com/travel/hotels) · [Goibibo](https://www.goibibo.com/hotels/) · [MakeMyTrip](https://www.makemytrip.com/hotels/) · [Booking.com](https://www.booking.com/) · [Agoda](https://www.agoda.com/) · [Hostelworld](https://www.hostelworld.com/) · [The Hosteller](https://www.thehosteller.com/) · [Tripadvisor](https://www.tripadvisor.in/)")
source = f"Sources: data/guides/{dest.id}.md · data/destinations.csv · travel_planner/costs.py"
st.caption(source)
lines.append(source)
st.download_button("Download trip brief", "\n\n".join(lines), f"{dest.id}-{start}.md", "text/markdown")
store.con.close()
