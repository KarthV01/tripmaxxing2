import asyncio
import hashlib
import hmac
import json
import os
import sqlite3
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import uuid4

import httpx
from fastapi import APIRouter, HTTPException, Query, Request, Response
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, Field, StringConstraints, ValidationError

from starlette.concurrency import run_in_threadpool

import normalizer
import planner
from db import connect, get_group
from optimizer import Visit, as_replacement, day_cost, pack, rank
from planning_models import GenerateTrip, Identifier, Itinerary, Label, Preferences, Suggestion
from services import geoapify, serper
from services.http import ProviderError

router = APIRouter()
DESTINATIONS = (
    "Amsterdam, Netherlands", "Barcelona, Spain", "Boston, Massachusetts", "Chicago, Illinois",
    "London, United Kingdom", "Los Angeles, California", "Mexico City, Mexico", "Miami, Florida",
    "New York City, New York", "Paris, France", "Positano, Italy", "Rome, Italy",
    "San Francisco, California", "Seattle, Washington", "Tokyo, Japan", "Toronto, Canada",
)


def owner(request: Request) -> str:
    if user := request.session.get("user"):
        return user["sub"]
    if "guest" not in request.session:
        request.session["guest"] = f"guest-{uuid4()}"
    return request.session["guest"]


def set_user(request: Request, user: dict) -> dict:
    if guest := request.session.get("guest"):
        with connect() as conn:
            conn.execute("UPDATE groups SET owner = ? WHERE owner = ?", (user["sub"], guest))
            conn.execute(
                """INSERT INTO trips (owner, id, payload, updated_at)
                   SELECT ?, id, payload, updated_at FROM trips WHERE owner = ?
                   ON CONFLICT (owner, id) DO NOTHING""",
                (user["sub"], guest),
            )
            conn.execute(
                """INSERT INTO preferences (owner, payload)
                   SELECT ?, payload FROM preferences WHERE owner = ?
                   ON CONFLICT (owner) DO NOTHING""",
                (user["sub"], guest),
            )
            conn.execute("DELETE FROM trips WHERE owner = ?", (guest,))
            conn.execute("DELETE FROM preferences WHERE owner = ?", (guest,))
    request.session.clear()
    request.session["user"] = user
    return {"user": user}


class Login(BaseModel):
    email: Annotated[str, StringConstraints(strip_whitespace=True, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")]
    password: str = Field(min_length=8, max_length=256, repr=False)


class Registration(Login):
    name: Label


def password_hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64 * 1024**2)


def account_user(account_id: str, email: str, name: str) -> dict:
    return {"sub": account_id, "email": email, "name": name, "picture": ""}


@router.post("/auth/register", status_code=201)
def register(body: Registration, request: Request):
    account_id = f"account-{uuid4()}"
    email = body.email.casefold()
    salt = os.urandom(16)
    digest = password_hash(body.password, salt)
    try:
        with connect() as conn:
            conn.execute("INSERT INTO accounts VALUES (?, ?, ?, ?, ?)", (account_id, email, body.name, salt, digest))
    except (sqlite3.IntegrityError, UniqueViolation) as exc:
        raise HTTPException(409, "An account already uses that email.") from exc
    return set_user(request, account_user(account_id, email, body.name))


@router.post("/auth/login")
def login(body: Login, request: Request):
    with connect() as conn:
        row = conn.execute("SELECT * FROM accounts WHERE email = ?", (body.email.casefold(),)).fetchone()
    digest = password_hash(body.password, row["salt"] if row else bytes(16))
    if row is None or not hmac.compare_digest(digest, row["password_hash"]):
        raise HTTPException(401, "Email or password is incorrect.")
    return set_user(request, account_user(row["id"], row["email"], row["name"]))


@router.get("/destinations/search")
async def search_destinations(q: Annotated[str, Query(min_length=1, max_length=200)]):
    query = q.strip().casefold()
    if not query:
        return []
    async with httpx.AsyncClient(timeout=4) as client:
        locations = await planner.optional(geoapify.geocode(client, q, autocomplete=True, city=True), [])
    matches = [*([name for name in DESTINATIONS if query in name.casefold()]), *(item.label for item in locations)]
    return list(dict.fromkeys(matches))[:8]


@router.get("/destinations/locate")
async def locate(q: Annotated[Label, Query()]):
    async with httpx.AsyncClient(timeout=5) as client:
        result = await planner.location_for(client, q)
    return result.point if result else None


@router.post("/trips/generate", response_model=Itinerary)
async def generate_trip(body: GenerateTrip, request: Request):
    subject = owner(request)
    async with httpx.AsyncClient(timeout=7) as client:
        itinerary = await planner.generate(client, body)
    await run_in_threadpool(store_trip, itinerary, subject)
    return itinerary


@router.post("/groups/{group_id}/generate", response_model=Itinerary)
async def generate_group_trip(group_id: Identifier, request: Request):
    subject = owner(request)
    group = await run_in_threadpool(get_group, group_id, subject)
    if group is None:
        raise HTTPException(404, "Group not found.")
    try:
        trip = planner.aggregate_group(group)
    except ValidationError as exc:
        raise HTTPException(422, exc.errors(include_context=False, include_input=False)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    async with httpx.AsyncClient(timeout=7) as client:
        itinerary = await planner.generate(client, trip, group_name=group["name"])
    await run_in_threadpool(store_trip, itinerary, subject)
    return itinerary


@router.put("/preferences")
def save_preferences(body: Preferences, request: Request):
    with connect() as conn:
        conn.execute(
            """INSERT INTO preferences (owner, payload) VALUES (?, ?)
               ON CONFLICT (owner) DO UPDATE SET payload = excluded.payload""",
            (owner(request), body.model_dump_json(exclude_none=True, exclude_unset=True)),
        )
    return body.model_dump(exclude_none=True, exclude_unset=True)


@router.get("/preferences")
def read_preferences(request: Request):
    with connect() as conn:
        row = conn.execute("SELECT payload FROM preferences WHERE owner = ?", (owner(request),)).fetchone()
    return json.loads(row["payload"]) if row else None


@router.post("/trips", status_code=201)
def save_trip(body: Itinerary, request: Request):
    store_trip(body, owner(request))
    return body


def store_trip(body: Itinerary, subject: str):
    with connect() as conn:
        conn.execute(
            """INSERT INTO trips (owner, id, payload, updated_at) VALUES (?, ?, ?, ?)
               ON CONFLICT (owner, id) DO UPDATE
               SET payload = excluded.payload, updated_at = excluded.updated_at""",
            (subject, body.id, body.model_dump_json(), datetime.now(timezone.utc).isoformat()),
        )


@router.get("/trips")
def list_trips(request: Request):
    with connect() as conn:
        rows = conn.execute(
            "SELECT payload FROM trips WHERE owner = ? ORDER BY updated_at DESC, id",
            (owner(request),),
        ).fetchall()
    return [json.loads(row["payload"]) for row in rows]


@router.get("/trips/{trip_id}")
def get_trip(trip_id: Identifier, request: Request):
    return read_trip(trip_id, owner(request))[0]


def read_trip(trip_id: str, subject: str):
    with connect() as conn:
        row = conn.execute("SELECT payload, updated_at FROM trips WHERE owner = ? AND id = ?", (subject, trip_id)).fetchone()
    if row is None:
        raise HTTPException(404, "Trip not found.")
    return json.loads(row["payload"]), row["updated_at"]


def update_trip(trip: Itinerary, subject: str, version: str):
    with connect() as conn:
        result = conn.execute(
            "UPDATE trips SET payload = ?, updated_at = ? WHERE owner = ? AND id = ? AND updated_at = ?",
            (trip.model_dump_json(), datetime.now(timezone.utc).isoformat(), subject, trip.id, version),
        )
        if not result.rowcount:
            raise HTTPException(409, "This trip changed during the update. Reload the itinerary and try again.")


@router.delete("/trips/{trip_id}", status_code=204)
def delete_trip(trip_id: Identifier, request: Request):
    with connect() as conn:
        result = conn.execute("DELETE FROM trips WHERE owner = ? AND id = ?", (owner(request), trip_id))
        if not result.rowcount:
            raise HTTPException(404, "Trip not found.")
    return Response(status_code=204)


class Regenerate(BaseModel):
    budget: int | None = Field(default=None, gt=0, le=1_200_000)


@router.post("/trips/{trip_id}/regenerate", response_model=Itinerary)
async def regenerate_trip(trip_id: Identifier, request: Request, body: Regenerate = Regenerate()):
    subject = owner(request)
    payload, version = await run_in_threadpool(read_trip, trip_id, subject)
    saved = Itinerary.model_validate(payload)
    if not saved.planningRequest:
        raise HTTPException(409, "Open the trip form to replan an itinerary saved before live planning.")
    options = saved.planningRequest
    if body.budget:
        options = options.model_copy(update={"budget": body.budget})
    async with httpx.AsyncClient(timeout=7) as client:
        itinerary = await planner.generate(client, options, trip_id=trip_id, group_name=saved.groupName)
    await run_in_threadpool(update_trip, itinerary, subject, version)
    return itinerary


class Alternatives(BaseModel):
    dayIndex: int = Field(ge=0)
    activityId: Identifier
    draft: Itinerary | None = None


class ApplySwap(Alternatives):
    replacementId: Identifier


async def load_alternatives(client, trip_id, body, request):
    version = None
    trip = body.draft
    if trip is None:
        payload, version = await run_in_threadpool(read_trip, trip_id, owner(request))
        trip = Itinerary.model_validate(payload)
    if trip.id != trip_id or body.dayIndex >= len(trip.days):
        raise HTTPException(404, "Trip day not found.")
    day = trip.days[body.dayIndex]
    target = next((item for item in day.activities if item.id == body.activityId), None)
    if target is None:
        raise HTTPException(404, "Activity not found.")
    options = trip.planningRequest
    if options:
        location = await planner.location_for(client, options.destination, city=True) or await planner.location_for(client, options.destination)
        discovery = await planner.discover(client, options, location, planner.dates_for(options))
        candidates = discovery.candidates
    else:
        options = GenerateTrip(destination=trip.destination, stops=trip.stops, startDate=trip.startDate,
                               endDate=trip.endDate, budget=trip.budgetUsd, dietary=trip.dietary,
                               preferences=Preferences(food="local", pace="balanced", setting="indoors", crowd="quiet"))
        candidates = list(normalizer.sample_candidates(trip.destination))
    used = {item.id for day in trip.days for item in day.activities}
    used.update(swap.replacement.id for swap in trip.swaps if swap.dayIndex != body.dayIndex)
    routes = planner.known_routes(day.activities)
    pool = planner.alternatives(candidates, options, day, target, used, routes)
    return trip, day, target, options, candidates, pool, routes, version


@router.post("/trips/{trip_id}/alternatives")
async def alternatives(trip_id: Identifier, body: Alternatives, request: Request):
    async with httpx.AsyncClient(timeout=7) as client:
        _, _, target, _, _, pool, _, _ = await load_alternatives(client, trip_id, body, request)
    return [as_replacement(item, target.kind) for item in pool]


@router.post("/trips/{trip_id}/swap", response_model=Itinerary)
async def apply_swap(trip_id: Identifier, body: ApplySwap, request: Request):
    async with httpx.AsyncClient(timeout=7) as client:
        trip, day, target, trip_input, candidates, pool, routes, version = await load_alternatives(client, trip_id, body, request)
        replacement = next((item for item in pool if item.id == body.replacementId), None)
        if not replacement:
            raise HTTPException(409, "This replacement is no longer available within the trip constraints.")
        by_id = {item.id: item for item in candidates}
        visits = [Visit(replacement, target.kind) if item.id == target.id else planner.existing_visit(item, by_id)
                  for item in day.activities]
        routes = await planner.route_visits(client, visits, trip_input.preferences.preferredMode or "walk", routes)
        activities, failed = pack(visits, trip_input, day.date, routes)
        if failed is not None:
            raise HTTPException(409, "The replacement's route does not fit the available schedule.")
    day.activities = activities
    day.dayCostUsd = day_cost(activities, trip.travelers)
    trip.totalCostUsd = round(sum(item.dayCostUsd for item in trip.days), 2)
    trip.totalTravelMin = sum(item.travelMinFromPrevious for day in trip.days for item in day.activities)
    trip.swaps = [swap for swap in trip.swaps if swap.dayIndex != body.dayIndex and swap.replacement.id != replacement.id]
    trip.extras = [item for item in trip.extras if item.id != replacement.id]
    trip.summary = None
    travel_warning = "Some travel times are approximate because a provider route was unavailable."
    if travel_warning not in trip.warnings and any(item.travelIsEstimated for day in trip.days for item in day.activities):
        trip.warnings.append(travel_warning)
    if version is not None:
        await run_in_threadpool(update_trip, trip, owner(request), version)
    return trip


class Nearby(BaseModel):
    location: Label
    draft: Itinerary | None = None


@router.post("/trips/{trip_id}/nearby", response_model=list[Suggestion])
async def nearby(trip_id: Identifier, body: Nearby, request: Request):
    trip = body.draft or Itinerary.model_validate(await run_in_threadpool(get_trip, trip_id, request))
    if trip.id != trip_id or not trip.planningRequest or not trip.planningRequest.preferences.openToSpontaneous:
        raise HTTPException(409, "Nearby discovery is unavailable for this trip.")
    options = trip.planningRequest
    async with httpx.AsyncClient(timeout=7) as client:
        place = await planner.location_for(client, body.location, bias=trip.location)
        if not place or (trip.location and normalizer.distance(trip.location, place.point) > 50):
            raise HTTPException(404, "Could not find that location near your destination.")
        attractions, restaurants = await asyncio.gather(
            planner.optional(geoapify.get_attractions(client, place.point, options.interests, nearby=True), []),
            planner.optional(serper.get_restaurants(client, place.label, trip.dietary,
                                                    options.preferences.cuisines or [], place.country_code), []),
        )
    used = {item.id for day in trip.days for item in day.activities}
    candidates = [*normalizer.attractions(attractions), *normalizer.restaurants(restaurants, place.point)]
    pool = [item for item in normalizer.deduped(candidates) if item.id not in used and item.location
            and normalizer.distance(place.point, item.location) <= 3]
    return rank(pool, options, max(0, trip.budgetUsd - trip.totalCostUsd))[:6]


class RouteRequest(BaseModel):
    places: list[Label] = Field(min_length=2, max_length=25)
    mode: Literal["DRIVE", "WALK", "BICYCLE", "TRANSIT"] = "DRIVE"


@router.post("/routes")
async def calculate_route(body: RouteRequest):
    if not geoapify.key():
        raise HTTPException(503, "Route estimates require a server-side Geoapify API key.")
    mode = {"DRIVE": "rideshare", "WALK": "walk", "BICYCLE": "bike", "TRANSIT": "transit"}[body.mode]
    async with httpx.AsyncClient(timeout=7) as client:
        try:
            origins = await geoapify.geocode(client, body.places[0])
            if not origins:
                raise HTTPException(404, "The route origin could not be located.")
            origin = origins[0]
            stops = await asyncio.gather(*(planner.stop_location(client, name, origin) for name in body.places[1:]))
            if any(stop is None for stop in stops):
                raise HTTPException(404, "A route stop could not be located.")
            route = await geoapify.get_route(client, [origin.point, *(stop.point for stop in stops)], mode)
        except ProviderError as exc:
            raise HTTPException(502, "Geoapify could not calculate a route between those places.") from exc
    return {"distanceMeters": route.meters, "duration": f"{route.minutes * 60}s", "coordinates": route.points}
