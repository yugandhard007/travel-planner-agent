"""Optional server-side lookups. No user notes, names or precise device location."""
import json
import math
import os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

IST = timezone(timedelta(hours=5, minutes=30))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(url, payload=None, headers=None):
    body = json.dumps(payload).encode() if payload is not None else None
    req = Request(url, data=body, headers=headers or {})
    with build_opener(NoRedirect).open(req, timeout=7) as result:
        return json.loads(result.read(2_000_000))


def maps(place, origin=None):
    prefix = "https://www.google.com/maps/"
    name = f"{place.name}, {place.state}, India"
    links = {label: prefix + "search/?" + urlencode({"api": 1, "query": query})
             for label, query in [("Area", name), ("Stays", "hotels near " + name),
                                  ("Food", "restaurants near " + name),
                                  ("Activities", "things to do near " + name)]}
    if origin:
        links["Directions"] = prefix + "dir/?" + urlencode(
            {"api": 1, "origin": origin + ", India", "destination": name})
    return links


def forecast(place, dates):
    fields = ["temperature_2m_min", "temperature_2m_max", "precipitation_probability_max"]
    key = os.getenv("OPEN_METEO_API_KEY")
    host = "customer-api" if key else "api"
    params = dict(latitude=place.lat, longitude=place.lon, daily=",".join(fields),
                  timezone="Asia/Kolkata", forecast_days=16)
    if key:
        params["apikey"] = key
    daily = fetch(f"https://{host}.open-meteo.com/v1/forecast?" + urlencode(params))["daily"]
    wanted = {day.isoformat() for day in dates}
    rows = []
    for day, low, high, rain in zip(daily["time"], *(daily[f] for f in fields), strict=True):
        if day not in wanted:
            continue
        if not all(type(v) in (int, float) and math.isfinite(v) for v in (low, high, rain)):
            continue
        if low <= high and 0 <= rain <= 100:
            rows.append({"Date": day, "Low °C": low, "High °C": high, "Peak rain chance %": rain})
    return rows


def enabled():
    return all(os.getenv(k) for k in ("BOOKING_API_KEY", "BOOKING_AFFILIATE_ID"))


def demand(action, payload):
    headers = {"Authorization": "Bearer " + os.environ["BOOKING_API_KEY"],
               "X-Affiliate-Id": os.environ["BOOKING_AFFILIATE_ID"],
               "Content-Type": "application/json"}
    data = fetch("https://demandapi.booking.com/3.2/accommodations/" + action, payload, headers)["data"]
    if not isinstance(data, list):
        raise ValueError("Unexpected partner response")
    return data


def stays(place, dates, adults, rooms):
    if not 1 <= rooms <= adults or len(dates) < 2:
        raise ValueError("Check guests and nights")
    data = demand("search", {
        "booker": {"country": "in", "platform": "desktop"},
        "checkin": dates[0].isoformat(), "checkout": dates[-1].isoformat(),
        "coordinates": {"latitude": place.lat, "longitude": place.lon, "radius": 10},
        "currency": "INR", "rows": 10,
        "guests": {"number_of_adults": adults, "number_of_rooms": rooms}})
    offers = []
    for row in data:
        url = row.get("url") or ""
        parsed = urlsplit(url)
        price = ((row.get("price") or {}).get("total") or {}).get("booker_currency")
        if ((row.get("currency") or {}).get("booker") == "INR" and type(price) in (int, float)
                and math.isfinite(price) and price > 0 and type(row.get("id")) is int
                and parsed.scheme == "https" and parsed.hostname in {"booking.com", "www.booking.com"}):
            offers.append({"id": row["id"], "total": price, "url": url})
    offers.sort(key=lambda o: o["total"])
    offers = offers[:5]
    if offers:
        details = demand("details", {"accommodations": [o["id"] for o in offers], "languages": ["en-gb"]})
        names = {d["id"]: (d.get("name") or {}).get("en-gb") for d in details}
        for o in offers:
            o["name"] = names.get(o["id"]) or f"Property {o['id']}"
    return offers


def review_signals(property_id):
    data = demand("reviews", {"accommodations": [property_id], "languages": ["en-gb"]})
    return [r["negative"] for item in data if item.get("id") == property_id
            for r in item.get("reviews", []) if r.get("text_meets_guidelines") is True
            and isinstance(r.get("negative"), str) and r["negative"].strip()]


def lookup(st, slot, identity, button, operation, minutes):
    now = datetime.now(IST)
    if button:
        st.session_state.pop(slot, None)
        try:
            with st.spinner("Checking provider…"):
                st.session_state[slot] = (identity, now, operation())
        except (OSError, AttributeError, ValueError, TypeError, KeyError, IndexError):
            st.warning("No usable provider response. Retry later or continue with manual planning.")
    result = st.session_state.get(slot)
    if result and result[0] == identity:
        if now - result[1] >= timedelta(minutes=minutes):
            st.caption("Snapshot expired. Refresh before using it.")
        else:
            st.caption(f"Retrieved {result[1]:%d %b %Y, %H:%M} IST · refresh after {minutes} min")
            return result[2]
    return None
