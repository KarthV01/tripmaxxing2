from dataclasses import dataclass
from datetime import date
from math import ceil

from normalizer import distance, norm, opening_windows
from planning_models import Activity, Candidate, Replacement, Suggestion, minutes
from services.geoapify import Route
from services.weather import adverse


@dataclass
class Visit:
    candidate: Candidate
    kind: str


def compatible(candidate, trip):
    prefs = trip.preferences
    avoided = {norm(value) for value in (prefs.avoidedTags or [])}
    tags = {norm(value) for value in [candidate.name, candidate.category, *candidate.tags,
                                    *candidate.cuisines, *candidate.interests]}
    if any(f" {tag} " in f" {descriptor} " for tag in avoided if tag for descriptor in tags):
        return False
    if not {norm(item) for item in (prefs.requiredAccessibility or [])}.issubset(
            norm(item) for item in candidate.accessibility):
        return False
    if prefs.includeTicketed is False and candidate.kind == "activity" and candidate.ticketed is not False:
        return False
    needs = {norm(item) for item in trip.dietary}
    if candidate.kind == "meal" and needs.intersection(norm(item) for item in candidate.blockedBy):
        return False
    return True


def fit(requested, actual):
    requested = {norm(value) for value in requested}
    return len(requested.intersection(norm(value) for value in actual)) / len(requested) if requested else None


def preference(candidate, trip, recent):
    prefs = trip.preferences
    values = [candidate.preferenceScore, fit(trip.interests, candidate.interests) if candidate.kind == "activity" else None,
              fit(prefs.cuisines or [], candidate.cuisines) if candidate.kind == "meal" else None,
              fit(prefs.preferredAmenities or [], candidate.amenities),
              float(candidate.setting == prefs.setting) if candidate.setting else None,
              float(candidate.foodStyle == prefs.food) if candidate.foodStyle else None,
              float(candidate.crowd == prefs.crowd) if candidate.crowd else None]
    if candidate.kind == "meal" and trip.dietary:
        values.extend([fit(trip.dietary, candidate.dietary)] * 3)
    if recent and prefs.variety == "mixed":
        values.append(float(candidate.category not in recent))
    values = [value for value in values if value is not None]
    return sum(values) / len(values) if values else None


def rank(candidates, trip, budget, forecast=None, previous=None, recent=()):
    scale = {"cheapest": .5, "flexible": 2}.get(trip.preferences.costPreference, 1)
    mode = trip.preferences.preferredMode or "walk"

    def score(item):
        outdoor = item.setting == "outdoors"
        weather_score = float(not outdoor or not adverse(forecast)) if forecast and item.setting else None
        dimensions = [(0.35, preference(item, trip, recent)),
                      (0.20, item.rating / 5 if item.rating is not None else None),
                      (0.20, 1 / (1 + item.priceUsd * trip.travelers / max(1, budget * scale))),
                      (0.15, 1 / (1 + estimate_travel(previous, item, mode) / 30) if previous else None),
                      (0.10, weather_score)]
        available = [(weight, value) for weight, value in dimensions if value is not None]
        return sum(weight * value for weight, value in available) / sum(weight for weight, _ in available)

    return sorted((item for item in candidates if item.priceUsd * trip.travelers <= budget + 1e-8
                   and compatible(item, trip)), key=lambda item: (-score(item), item.priceUsd, item.id))


def estimate_travel(previous, candidate, mode):
    if not previous:
        return 0
    if previous.location and candidate.location:
        km = distance(previous.location, candidate.location)
        speed, wait = {"walk": (4.5, 0), "transit": (17, 10), "rideshare": (28, 5), "bike": (14, 1)}[mode]
        return ceil(km * 1.3 / speed * 60) + wait if km > .05 else 0
    if candidate.kind == "stop" or previous.kind == "stop":
        return 30
    return 12 if previous.kind == candidate.kind else 18


def as_replacement(candidate, kind):
    return Replacement(**candidate.model_dump(include=set(Suggestion.model_fields)), kind=kind)


def time_string(value):
    return f"{value // 60:02d}:{value % 60:02d}"


def pack(visits, trip, day: date, routes: dict[tuple[str, str], Route] | None = None):
    """Return the packed prefix and the index of the first infeasible visit, if any."""
    activities = []
    cursor = minutes(trip.dayStart)
    day_end = minutes(trip.dayEnd)
    previous = None
    mode = trip.preferences.preferredMode or "walk"
    for index, visit in enumerate(visits):
        item, kind = visit.candidate, visit.kind
        route = routes.get((previous.id, item.id)) if previous and routes else None
        travel = route.minutes if route else estimate_travel(previous, item, mode)
        earliest, latest = cursor + travel, day_end
        if kind == "lunch":
            earliest, latest = max(earliest, 11 * 60 + 30), min(latest, 16 * 60)
        elif kind == "dinner":
            earliest = max(earliest, 17 * 60)
        duration = item.durationMin
        if event := item.eventStart:
            fixed = minutes(event.time())
            if event.date() != day or earliest > fixed:
                return activities, index
            earliest = fixed
            if item.eventEnd and item.eventEnd.date() == day:
                duration = minutes(item.eventEnd.time()) - fixed
        windows = opening_windows(item.openingHours, day)
        if windows is None and item.opensAt and item.closesAt:
            windows = [(minutes(item.opensAt), minutes(item.closesAt))]
        possible = windows if windows is not None else [(0, day_end)]
        start = next((max(earliest, opened) for opened, closed in possible
                      if max(earliest, opened) + duration <= min(closed, latest)
                      and (not item.eventStart or earliest >= opened)), None)
        if start is None or duration <= 0:
            return activities, index
        matching = next(((opened, closed) for opened, closed in possible if opened <= start < closed), None)
        details = as_replacement(item, kind).model_dump()
        details.update(durationMin=duration, hoursVerified=windows is not None or item.eventStart is not None)
        if windows is not None and matching:
            details["opensAt"] = time_string(matching[0])
            details["closesAt"] = time_string(min(matching[1], 1439))
        if kind in ("lunch", "dinner") and trip.dietary and item.source != "sample":
            details["dietaryStatus"] = "verified" if fit(trip.dietary, item.dietary) == 1 else "unverified"
        cursor = start + duration
        activities.append(Activity(**details, startTime=time_string(start), endTime=time_string(cursor),
                                   travelMinFromPrevious=travel, travelIsEstimated=bool(previous and not route),
                                   route=route.points if route else []))
        previous = item
    return activities, None


def plan_day(candidates, trip, day, budget, forecast, used, stop):
    slots = ["activity", "lunch", "activity"]
    if trip.preferences.pace == "packed":
        slots.extend(["activity", "dinner"])
    elif trip.preferences.pace == "balanced":
        slots.append("dinner")
    if stop:
        slots.append("stop")
    visits = []
    remaining = budget
    for slot in slots:
        previous = visits[-1].candidate if visits else None
        if slot == "stop":
            pool = [stop]
        elif slot == "activity":
            pool = [item for item in candidates if item.kind == "activity" and item.eventStart is None]
        else:
            pool = [item for item in candidates if item.kind == "meal" and item.mealSlot in (None, slot)]
        pool = [item for item in pool if item.id not in used and all(item.id != visit.candidate.id for visit in visits)]
        allowance = remaining
        if slot == "activity" and not any(visit.kind == "lunch" for visit in visits):
            meals = [item.priceUsd * trip.travelers for item in candidates if item.kind == "meal" and item.id not in used
                     and item.mealSlot != "dinner" and compatible(item, trip) and item.priceUsd * trip.travelers <= remaining]
            allowance -= min(meals, default=0)
        ordered = pool if slot == "stop" else rank(pool, trip, allowance, forecast, previous,
                                                    [visit.candidate.category for visit in visits])
        for candidate in ordered:
            visit = Visit(candidate, slot)
            if pack([*visits, visit], trip, day)[1] is None:
                visits.append(visit)
                remaining -= candidate.priceUsd * trip.travelers
                break

    events = rank([item for item in candidates if item.eventStart and item.eventStart.date() == day and item.id not in used],
                  trip, budget, forecast)
    # A dated event can replace one flexible attraction or fill an open activity slot.
    for event in events:
        removable = [None] if sum(visit.kind == "activity" for visit in visits) < slots.count("activity") else []
        removable += [index for index, visit in reversed(list(enumerate(visits))) if visit.kind == "activity"]
        for index in removable:
            rest = [visit for position, visit in enumerate(visits) if position != index]
            if (event.priceUsd + sum(visit.candidate.priceUsd for visit in rest)) * trip.travelers > budget + 1e-8:
                continue
            for position in range(len(rest) + 1):
                proposed = [*rest[:position], Visit(event, "activity"), *rest[position:]]
                if pack(proposed, trip, day)[1] is None:
                    return proposed
    return visits


def day_cost(activities, travelers):
    return round(sum(item.priceUsd for item in activities) * travelers, 2)
