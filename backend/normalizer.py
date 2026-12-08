from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, time
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import ValidationError

from planning_models import Candidate, Point

CATALOG = json.loads(Path(__file__).with_name("places.json").read_text(encoding="utf-8"))
CATEGORY_RULES = (
    ("entertainment.museum", "Museum", ["Art", "History"], "indoors", 90, 25, True),
    ("entertainment.culture.gallery", "Gallery", ["Art"], "indoors", 60, 15, None),
    ("leisure.park", "Park", ["Outdoors"], "outdoors", 60, 0, None),
    ("natural", "Nature", ["Outdoors"], "outdoors", 75, 0, None),
    ("heritage", "Historic site", ["History"], None, 60, 15, None),
    ("commercial", "Shopping", ["Shopping"], "indoors", 60, 0, False),
    ("adult.nightclub", "Nightlife", ["Nightlife"], "indoors", 90, 30, True),
    ("entertainment.culture", "Culture", ["Art", "Nightlife"], "indoors", 90, 30, None),
)
DIETS = {"vegetarian": "Vegetarian", "vegan": "Vegan", "gluten_free": "Gluten-free", "halal": "Halal"}
DAY_NAMES = ("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su")
HOURS = re.compile(r"(?:(?P<days>[A-Za-z,\-]+)\s+)?(?P<hours>off|\d\d:\d\d-\d\d:\d\d(?:,\d\d:\d\d-\d\d:\d\d)*)$")
DATE_TEXT = re.compile(r"\b(?:20\d{2}-\d{2}-\d{2}|(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+20\d{2})\b", re.I)
TIME_TEXT = re.compile(r"\b(?:\d{1,2}(?::[0-5]\d)?\s*[ap]\.?\s*m\.?|(?:[01]\d|2[0-3]):[0-5]\d)\b", re.I)


def clean(value, limit=300):
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def safe_url(value):
    if not isinstance(value, str) or len(value) > 2048 or any(ord(char) <= 32 for char in value):
        return None
    try:
        parsed = urlsplit(value)
        if parsed.scheme in ("https", "http") and parsed.hostname and not parsed.username and not parsed.password:
            return value
    except ValueError:
        pass
    return None


def point(lat, lng):
    try:
        return Point(lat=lat, lng=lng)
    except ValidationError:
        return None


def place_id(source, value):
    return f"{source}-{hashlib.sha256(str(value).encode()).hexdigest()[:20]}"


def distance(first, second):
    from math import asin, cos, radians, sin, sqrt
    lat1, lat2 = radians(first.lat), radians(second.lat)
    term = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin(radians(second.lng - first.lng) / 2) ** 2
    return 12742 * asin(sqrt(min(1, max(0, term))))


def norm(value):
    return " ".join(re.findall(r"\w+", value.casefold()))


def sample_candidates(destination):
    for row in CATALOG:
        sample = dict(row)
        kind = sample.pop("kind")
        sample["summary"] = sample["summary"].replace("{city}", destination)
        yield Candidate(**sample, name=row["title"].replace("{city}", destination),
                        kind="activity" if kind == "activity" else "meal",
                        mealSlot=None if kind == "activity" else kind,
                        source="sample", dietary=[label for label in (*DIETS.values(), "No seafood")
                                                 if label not in row["blockedBy"]])


def attractions(features):
    for feature in features:
        if not isinstance(feature, dict):
            continue
        row = feature.get("properties") or {}
        raw = (row.get("datasource") or {}).get("raw") or {}
        name = clean(row.get("name"), 200)
        location = point(row.get("lat"), row.get("lon"))
        if not name or not location:
            continue
        categories = row.get("categories") or []
        rule = next((rule for rule in CATEGORY_RULES if any(item.startswith(rule[0]) for item in categories)), None)
        _, category, interests, setting, duration, cost, ticketed = rule or ("", "Attraction", [], None, 60, 15, None)
        address = clean(row.get("formatted") or row.get("address_line2"))
        fee = raw.get("fee")
        if fee == "no":
            cost, ticketed = 0, False
        elif fee == "yes":
            cost, ticketed = max(cost, 15), True
        yield Candidate(
            id=place_id("geo", row.get("place_id") or (name, location)), name=name, kind="activity",
            category=category, interests=interests, setting=setting, durationMin=duration, priceUsd=cost,
            summary=clean(raw.get("description")) or address or f"{category} listed by Geoapify.",
            location=location, address=address or None, source="geoapify", ticketed=ticketed,
            providerRef=clean(row.get("place_id")) or None,
            sourceUrl=safe_url(row.get("website") or raw.get("website")), openingHours=clean(row.get("opening_hours") or raw.get("opening_hours")) or None,
            accessibility=["wheelchair", "wheelchair accessible"] if raw.get("wheelchair") == "yes" else [],
            amenities=[label for field, label in (("internet_access", "Wi-Fi"), ("toilets", "restroom")) if raw.get(field) in {"yes", "wlan"}],
            tags=[label for field, label in (("smoking", "smoking"), ("drink:alcohol", "alcohol")) if raw.get(field) == "yes"] +
                 (["alcohol"] if category == "Nightlife" else []),
        )


def enrich_details(candidate, features):
    for feature in features:
        if not isinstance(feature, dict):
            continue
        row = feature.get("properties") or {}
        raw = (row.get("datasource") or {}).get("raw") or {}
        if not candidate.sourceUrl:
            candidate.sourceUrl = safe_url(row.get("website") or raw.get("website"))
        if not candidate.openingHours:
            candidate.openingHours = clean(row.get("opening_hours") or raw.get("opening_hours")) or None
        if raw.get("wheelchair") == "yes":
            candidate.accessibility = ["wheelchair", "wheelchair accessible"]
        if raw.get("fee") == "no":
            candidate.priceUsd, candidate.ticketed = 0, False
        if raw.get("fee") == "yes":
            candidate.priceUsd, candidate.ticketed = max(candidate.priceUsd, 15), True


def dietary_evidence(category, row):
    name = norm(category)
    tags = row.get("dietaryTags") or []
    tags = {norm(tag) for tag in tags if isinstance(tag, str)} if isinstance(tags, list) else set()
    # Search terms describe relevance. Only explicit listing metadata establishes compatibility.
    for code in DIETS:
        term = norm(code.replace("_", " "))
        if re.search(rf"\b{term}\b", name):
            tags.add(term)
    if "vegan" in tags:
        tags.add("vegetarian")
    if "vegetarian" in tags:
        tags.add("no seafood")
    verified = [label for code, label in DIETS.items() if norm(code.replace("_", " ")) in tags]
    if "no seafood" in tags:
        verified.append("No seafood")
    return verified


def restaurants(rows, center=None):
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = clean(row.get("title"), 200)
        if not name:
            continue
        address = clean(row.get("address"))
        location = point(row.get("latitude"), row.get("longitude"))
        if center and location and distance(center, location) > 40:
            continue
        category = clean(row.get("category") or row.get("type"), 120) or "Restaurant"
        tier = row.get("priceLevel")
        levels = {"$": 15, "$$": 28, "$$$": 55, "$$$$": 90, "1": 15, "2": 28, "3": 55, "4": 90}
        dietary = dietary_evidence(category, row)
        rating_count = row.get("ratingCount")
        cuisines = [category.rsplit(" restaurant", 1)[0]] if category.casefold().endswith(" restaurant") else []
        if "vegan" in norm(category) or "vegetarian" in norm(category):
            cuisines = []
        try:
            yield Candidate(
                id=place_id("restaurant", row.get("cid") or row.get("placeId") or (name, address)), name=name,
                category=category, kind="meal", summary=address or f"{category} listed by Serper Places.",
                durationMin=60, priceUsd=levels.get(str(tier), 24), rating=row.get("rating"), cuisines=cuisines,
                location=location, address=address or None, source="serper", sourceUrl=safe_url(row.get("website")),
                openingHours=clean(row.get("openingHours")) or None,
                crowd=("popular" if rating_count >= 1500 else "quiet") if isinstance(rating_count, int) else None,
                foodStyle=("iconic" if rating_count >= 1500 else "local") if isinstance(rating_count, int) else None,
                dietary=dietary, dietaryStatus="verified" if dietary else "unverified", ticketed=False,
            )
        except ValidationError:
            continue


def search_results(data):
    return [{"title": clean(row.get("title"), 250), "snippet": clean(row.get("snippet"), 450), "link": row["link"]}
            for row in (data.get("organic") or [])[:12]
            if isinstance(row, dict) and safe_url(row.get("link"))]


def parse_date(text):
    match = DATE_TEXT.search(text)
    if not match:
        return None
    value = match[0]
    try:
        if value[0].isdigit():
            return date.fromisoformat(value)
        month, day, year = re.sub(r"(?<=\d)(st|nd|rd|th)\b|[.,]", "", value, flags=re.I).split()
        return datetime.strptime(f"{month[:3]} {day} {year}", "%b %d %Y").date()
    except ValueError:
        return None


def parse_time(text):
    match = TIME_TEXT.search(text)
    if not match:
        return None
    value = re.sub(r"[.\s]", "", match[0]).upper()
    try:
        pattern = "%H:%M" if not value.endswith("M") else "%I:%M%p" if ":" in value else "%I%p"
        return datetime.strptime(value, pattern).time()
    except ValueError:
        return None


def explicit_event(row):
    title, snippet = row["title"], row["snippet"]
    text = f"{title} {snippet}"
    dates = {parse_date(match[0]) for match in DATE_TEXT.finditer(text)} - {None}
    starts = {parse_time(match[0]) for match in TIME_TEXT.finditer(text)} - {None}
    if len(dates) != 1 or len(starts) != 1:
        return None
    # Serper's organic results can support a dated event when they name the venue explicitly.
    venue = re.search(r"\bVenue:\s*(?P<venue>[^|?;!?.]{3,100}?)(?=\s*[|?;!?.]|$)", snippet, re.I)
    if not venue:
        return None
    name = clean(re.split(r"\s+[|???]\s+", title, maxsplit=1)[0], 200)
    if not name or re.search(r"\b(?:events (?:in|calendar|near|this)|things to do|what's on)\b", name, re.I):
        return None
    return name, clean(venue["venue"]), row["link"], datetime.combine(dates.pop(), starts.pop()), snippet


def event_evidence(data, results, extraction):
    for row in data.get("events") or []:
        if not isinstance(row, dict):
            continue
        name, venue = clean(row.get("title") or row.get("name")), clean(row.get("venue") or row.get("address"))
        source = safe_url(row.get("link"))
        try:
            start = datetime.fromisoformat(row.get("startDate", ""))
        except (TypeError, ValueError):
            start = None
        if not start or "T" not in row.get("startDate", ""):
            day = parse_date(clean(row.get("date")))
            clock = parse_time(clean(row.get("time")))
            start = datetime.combine(day, clock) if day and clock else None
        if name and venue and source and start:
            yield name, venue, source, start.replace(tzinfo=None), clean(row.get("snippet"))
    for event in extraction.events if extraction else []:
        if event.resultIndex >= len(results):
            continue
        row = results[event.resultIndex]
        text = f"{row['title']} {row['snippet']}".casefold()
        evidence = (event.name, event.venue, event.dateQuote, event.timeQuote)
        if not all(value.casefold() in text for value in evidence):
            continue
        if parse_date(event.dateQuote) != event.start.date() or parse_time(event.timeQuote) != event.start.time():
            continue
        yield event.name, event.venue, row["link"], event.start.replace(tzinfo=None), row["snippet"]
    for row in results:
        if event := explicit_event(row):
            yield event


def admission(data, name, country):
    direct = re.compile(r"\b(?:general admission|regular admission|adult(?:s| tickets?| admission)?|full price)\s*(?:\([^)]{1,30}\))?\s*[:–—-]?\s*(?P<currency>US\$|USD\s*|\$)\s*(?P<amount>\d{1,3}(?:\.\d{2})?)(?!(?:\d|[.,]\d))", re.I)
    for row in search_results(data):
        text = f"{row['title']} {row['snippet']}"
        if norm(name) not in norm(text):
            continue
        if match := direct.search(text):
            if match["currency"] == "$" and country != "us":
                continue
            return float(match["amount"]), row["link"]
    return None


def deduped(candidates):
    unique = []
    for candidate in candidates:
        if any(candidate.id == other.id or (norm(candidate.name) == norm(other.name)
               and candidate.eventStart == other.eventStart and (not candidate.location or not other.location
                    or distance(candidate.location, other.location) < 0.4)) for other in unique):
            continue
        unique.append(candidate)
    return unique


def minute_time(value):
    if value == "24:00":
        return 1440
    clock = time.fromisoformat(value)
    return clock.hour * 60 + clock.minute


def opening_windows(raw, day):
    """Return known windows, an empty list for closed, or None for unsupported syntax."""
    if not raw:
        return None
    if raw == "24/7":
        return [(0, 1440)]
    windows = []
    for rule in raw.split(";"):
        match = HOURS.fullmatch(rule.strip())
        if not match:
            return None
        if match["days"]:
            days = set()
            for span in match["days"].split(","):
                start, _, finish = span.partition("-")
                if start not in DAY_NAMES or (finish and finish not in DAY_NAMES):
                    return None
                first, last = DAY_NAMES.index(start), DAY_NAMES.index(finish or start)
                days.update(index % 7 for index in range(first, last + (8 if last < first else 1)))
            if day.weekday() not in days:
                continue
        if match["hours"] == "off":
            windows.clear()
            continue
        for interval in match["hours"].split(","):
            try:
                start, end = map(minute_time, interval.split("-"))
            except ValueError:
                return None
            if end <= start:
                return None
            windows.append((start, end))
    return sorted(windows)
