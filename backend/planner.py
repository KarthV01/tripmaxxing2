from __future__ import annotations

import asyncio
import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx

import normalizer as normalize
from optimizer import Visit, as_replacement, compatible, day_cost, pack, plan_day, rank
from planning_models import Candidate, Day, GenerateTrip, Itinerary, Preferences, Swap
from services import bedrock, geoapify, serper, weather
from services.http import ProviderError, cached, remember

DAY_LIMIT = 5


@dataclass
class Discovery:
    candidates: list[Candidate]
    warnings: list[str]


async def optional(operation, fallback=None):
    try:
        return await operation
    except ProviderError:
        return fallback


def dates_for(trip):
    return [trip.startDate + timedelta(days=offset) for offset in range(min(DAY_LIMIT, (trip.endDate - trip.startDate).days + 1))]


async def event_candidates(client, data, location, trip, dates):
    if not data:
        return []
    results = normalize.search_results(data)
    extracted = await bedrock.extract_events(results, trip.destination, dates[0], dates[-1])
    evidence = {}
    for name, venue, url, start, snippet in normalize.event_evidence(data, results, extracted):
        if dates[0] <= start.date() <= dates[-1]:
            evidence.setdefault((normalize.norm(name), start), (name, venue, url, start, snippet))

    async def candidate(name, venue, url, start, snippet):
        points = await optional(geoapify.geocode(client, f"{venue}, {trip.destination}",
                                                bias=location.point if location else None), [])
        point = points[0].point if points else None
        if location and point and normalize.distance(location.point, point) > 40:
            return None
        quote = normalize.admission({"organic": [{"title": name, "snippet": snippet, "link": url}]}, name,
                                    location.country_code if location else None)
        return Candidate(id=normalize.place_id("event", (normalize.norm(name), start.isoformat())), name=name,
                         category="Event", summary=f"At {venue}. Check the listing for current ticket availability.",
                         kind="activity", durationMin=90, priceUsd=quote[0] if quote else 45, priceIsEstimated=True,
                         priceSourceUrl=quote[1] if quote else None, source="serper", sourceUrl=url,
                         location=point, address=venue, interests=["Art", "Nightlife"], eventStart=start, ticketed=True)

    return [value for value in await asyncio.gather(*(candidate(*item) for item in list(evidence.values())[:6])) if value]


async def discover(client, trip, location, dates):
    prefs = trip.preferences
    country = location.country_code if location else None
    cache_key = ("discovery", trip.destination.casefold(), tuple(dates), tuple(sorted(trip.interests)),
                 tuple(sorted(trip.dietary)), json.dumps(prefs.model_dump(), sort_keys=True))
    if (hit := cached(cache_key)) is not None:
        return hit
    attractions_data, restaurants_data, event_data = await asyncio.gather(
        optional(geoapify.get_attractions(client, location.point, trip.interests)) if location else asyncio.sleep(0),
        optional(serper.get_restaurants(client, trip.destination, trip.dietary, prefs.cuisines or [], country)),
        optional(serper.get_events(client, trip.destination, dates[0], dates[-1], country))
        if prefs.includeTicketed is not False else asyncio.sleep(0),
    )
    attractions = list(normalize.attractions(attractions_data or []))
    meals = list(normalize.restaurants(restaurants_data or [], location.point if location else None))
    warnings = []
    if attractions_data is None:
        warnings.append("Live attractions were unavailable. Sample attractions may appear in this plan.")
    if restaurants_data is None:
        warnings.append("Live restaurant listings were unavailable. Sample meals may appear in this plan.")
    if event_data is None and prefs.includeTicketed is not False:
        warnings.append("Event listings were unavailable for this plan.")
    sample = [item for item in normalize.sample_candidates(trip.destination)
              if (item.kind == "activity" and attractions_data is None) or (item.kind == "meal" and restaurants_data is None)]
    events = await event_candidates(client, event_data, location, trip, dates)
    if event_data is not None and not events:
        warnings.append("No events with a confirmed date and start time were found for your dates.")
    candidates = normalize.deduped([*attractions, *meals, *events, *sample])
    live = [candidate for candidate in candidates if candidate.source != "sample"]

    # Shortlist prices by preference without tying discovery to the user's current budget.
    shortlist = rank([item for item in attractions if item.priceUsd and compatible(item, trip)], trip, 1_200_000)[:4]

    async def prices():
        if not serper.key():
            return
        replies = await asyncio.gather(*(optional(serper.get_activity_prices(client, item.name, trip.destination, country))
                                         for item in shortlist))
        return [normalize.admission(reply, item.name, country) if reply else None
                for item, reply in zip(shortlist, replies)]

    async def details():
        missing = [item for item in shortlist if item.providerRef and not item.openingHours][:2]
        results = await asyncio.gather(*(optional(geoapify.get_place_details(client, item.providerRef), []) for item in missing))
        for item, features in zip(missing, results):
            normalize.enrich_details(item, features)

    scores, quotes, _ = await asyncio.gather(bedrock.rank_activities(live, trip), prices(), details())
    for item, quote in zip(shortlist, quotes or []):
        if quote and item.ticketed is not False:
            # Fees, availability, and provider prices can change after discovery.
            item.priceUsd, item.priceSourceUrl = quote
    for candidate in live:
        candidate.preferenceScore = scores.get(candidate.id)
    discovery = Discovery(candidates, warnings)
    # A provider outage should recover without leaving the fallback cached for the full interval.
    return remember(cache_key, discovery, 30 if attractions_data is None or restaurants_data is None else 300)


async def route_visits(client, visits, mode, routes):
    routes = dict(routes)
    pairs = {(first.candidate.id, second.candidate.id): (first.candidate.location, second.candidate.location)
             for first, second in zip(visits, visits[1:])
             if first.candidate.location and second.candidate.location and (first.candidate.id, second.candidate.id) not in routes}
    if not geoapify.key():
        return routes
    semaphore = asyncio.Semaphore(6)

    async def route(points):
        async with semaphore:
            return await optional(geoapify.get_route(client, list(points), mode))

    routes.update(zip(pairs, await asyncio.gather(*(route(points) for points in pairs.values()))))
    return routes


async def validated_day(client, visits, trip, day):
    routes = {}
    while visits:
        routes = await route_visits(client, visits, trip.preferences.preferredMode or "walk", routes)
        activities, failed = pack(visits, trip, day, routes)
        if failed is None:
            return activities, routes
        visits = [visit for index, visit in enumerate(visits) if index != failed]
    return [], routes


def existing_visit(activity, by_id):
    basis = by_id.get(activity.id)
    details = basis.model_dump(exclude={"kind", "openingHours"}) if basis else {}
    details.update(activity.model_dump(include=set(Candidate.model_fields) - {"kind"}))
    kind = "meal" if activity.kind in ("lunch", "dinner") else activity.kind
    return Visit(Candidate(**details, kind=kind), activity.kind)


def known_routes(activities):
    return {(first.id, second.id): geoapify.Route(second.travelMinFromPrevious, 0, second.route)
            for first, second in zip(activities, activities[1:]) if not second.travelIsEstimated}


def find_swap(candidates, trip, day, day_index, used, routes):
    by_id = {item.id: item for item in candidates}
    visits = [existing_visit(activity, by_id) for activity in day.activities]
    for target in sorted(day.activities, key=lambda item: -item.priceUsd):
        pool = alternatives(candidates, trip, day, target, used, routes, visits)
        if pool:
            return Swap(dayIndex=day_index, activityId=target.id, replacement=as_replacement(pool[0], target.kind))
    return None


def alternatives(candidates, trip, day, target, used, routes, visits=None):
    if target.kind == "stop" or not target.priceUsd:
        return []
    by_id = {item.id: item for item in candidates}
    visits = visits or [existing_visit(activity, by_id) for activity in day.activities]
    kind = "activity" if target.kind == "activity" else "meal"
    pool = rank([item for item in candidates if item.kind == kind and item.mealSlot in (None, target.kind)
                 and item.id not in used and item.priceUsd < target.priceUsd
                 and (target.source == "sample" or item.source != "sample")], trip,
                target.priceUsd * trip.travelers, day.forecast)
    return sorted((item for item in pool if pack([
        Visit(item, target.kind) if visit.candidate.id == target.id else visit for visit in visits
    ], trip, day.date, routes)[1] is None), key=lambda item: item.priceUsd)


async def location_for(client, destination, **kwargs):
    return next(iter(await optional(geoapify.geocode(client, destination, **kwargs), [])), None)


async def stop_location(client, label, origin):
    if not origin or "," in label:
        return await location_for(client, label)
    nearby = await location_for(client, label, bias=origin.point)
    if nearby and normalize.distance(origin.point, nearby.point) <= 50:
        return nearby
    return await location_for(client, label) or nearby


async def generate(client, trip, *, trip_id=None, group_name=None):
    dates = dates_for(trip)
    location = await location_for(client, trip.destination, city=True) or await location_for(client, trip.destination)
    discovery, forecasts, stop_locations = await asyncio.gather(
        discover(client, trip, location, dates),
        optional(weather.get_forecast(client, location.point, dates), {}) if location else asyncio.sleep(0, result={}),
        asyncio.gather(*(stop_location(client, stop, location) for stop in trip.stops[:len(dates)])),
    )
    candidates = discovery.candidates
    remaining = trip.budget
    used = set()
    days = []
    stops_scheduled = set()
    warnings = list(discovery.warnings)
    for index, day in enumerate(dates):
        stop = None
        if index < len(stop_locations):
            name, resolved_stop = trip.stops[index], stop_locations[index]
            stop = Candidate(id=f"stop-{index}", name=name, category="Extra stop", kind="stop", durationMin=60,
                             priceUsd=0, summary=f"Time to explore {name}.", source="user",
                             location=resolved_stop.point if resolved_stop else None)
        forecast = forecasts.get(day)
        visits = plan_day(candidates, trip, day, remaining / (len(dates) - index), forecast, used, stop)
        activities, _ = await validated_day(client, visits, trip, day)
        used.update(item.id for item in activities)
        stops_scheduled.update(item.id for item in activities if item.kind == "stop")
        cost = day_cost(activities, trip.travelers)
        remaining = round(remaining - cost, 2)
        days.append(Day(date=day, forecast=forecast, activities=activities, dayCostUsd=cost,
                        outfit=weather.clothing(forecast) if forecast else None))
    swaps = []
    for index, day in enumerate(days):
        if swap := find_swap(candidates, trip, day, index, used, known_routes(day.activities)):
            swaps.append(swap)
            used.add(swap.replacement.id)
    extras = [item for item in rank([item for item in candidates if item.id not in used and item.eventStart is None],
                                    trip, remaining)[:3]] if trip.preferences.openToSpontaneous else []
    if len(forecasts) < len(dates):
        warnings.append("Open-Meteo forecasts were unavailable for some trip dates.")
    if dates[-1] != trip.endDate:
        warnings.append(f"This itinerary covers the first {DAY_LIMIT} days of your trip.")
    if unscheduled := [name for index, name in enumerate(trip.stops) if f"stop-{index}" not in stops_scheduled]:
        warnings.append(f"Extra stops outside the available schedule: {', '.join(unscheduled)}.")
    if any(not day.activities for day in days):
        warnings.append("Some days have no stops that fit the trip constraints.")
    if any(not any(item.kind == "lunch" for item in day.activities) for day in days):
        warnings.append("Some days have no lunch scheduled within the available time and budget.")
    if trip.dietary and any(item.dietaryStatus == "unverified" for day in days for item in day.activities):
        warnings.append("Confirm listed dietary requirements directly with the restaurant before visiting.")
    if any(item.travelIsEstimated for day in days for item in day.activities):
        warnings.append("Some travel times are approximate because a provider route was unavailable.")
    sources = {item.source for day in days for item in day.activities if item.source != "user"}
    sources.update(item.source for item in extras)
    source = "mixed" if "sample" in sources and len(sources) > 1 else "sample" if sources == {"sample"} else "live"
    if not sources and (not geoapify.key() and not serper.key()):
        source = "sample"
    itinerary = Itinerary(id=trip_id or f"trip-{uuid4().hex}", destination=trip.destination, stops=trip.stops,
                          startDate=trip.startDate, endDate=trip.endDate, budgetUsd=trip.budget,
                          days=days, swaps=swaps, extras=extras, warnings=warnings, dataSource=source,
                          dietary=trip.dietary, travelers=trip.travelers, location=location.point if location else None,
                          transport=trip.preferences.preferredMode or "walk", groupName=group_name,
                          totalCostUsd=round(sum(day.dayCostUsd for day in days), 2),
                          totalTravelMin=sum(item.travelMinFromPrevious for day in days for item in day.activities),
                          createdAt=datetime.now(timezone.utc).isoformat(), planningRequest=trip)
    if sources - {"sample"} and (narrative := await bedrock.explain_itinerary(itinerary)):
        itinerary.summary = narrative.summary
        for day in itinerary.days:
            if day.forecast and (outfit := narrative.outfits.get(day.date.isoformat())) and len(outfit) <= 240:
                day.outfit = outfit
    return itinerary


def aggregate_group(group):
    members = group["members"]

    def majority(field):
        return Counter(member[field] for member in members).most_common(1)[0][0]

    def all_items(field):
        return list(dict.fromkeys(item for member in members for item in member[field]))

    if len({normalize.norm(member["destination"]) for member in members}) != 1:
        raise ValueError("Group members must agree on a destination before planning.")
    transport = majority("transport")
    preferences = Preferences(food=majority("foodStyle"), pace=majority("pace"), setting=majority("setting"),
                              crowd=majority("crowd"), variety=majority("variety"),
                              costPreference=majority("costPreference"), avoidedTags=all_items("exclusions"),
                              preferredMode=None if transport == "flexible" else transport,
                              includeTicketed=all(member["includeTicketed"] for member in members),
                              openToSpontaneous=all(member["openToSpontaneous"] for member in members))
    return GenerateTrip(destination=members[0]["destination"], stops=all_items("stops"), travelers=len(members),
                        startDate=max(member["startDate"] for member in members),
                        endDate=min(member["endDate"] for member in members),
                        dayStart=max(member["dayStart"] for member in members), dayEnd=min(member["dayEnd"] for member in members),
                        budget=min(member["budgetUsd"] for member in members) * len(members),
                        dietary=all_items("dietary"), interests=all_items("interests"), preferences=preferences)
