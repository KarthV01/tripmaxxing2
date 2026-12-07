import hashlib
import hmac
import json
import os
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

import httpx
from fastapi import APIRouter, HTTPException, Query, Request, Response
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, Field, StringConstraints, model_validator

from db import connect

router = APIRouter()
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,80}$")]
CATALOG = json.loads(Path(__file__).with_name("places.json").read_text(encoding="utf-8"))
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


class Preferences(BaseModel):
    food: Literal["local", "iconic"]
    pace: Literal["relaxed", "packed"]
    setting: Literal["indoors", "outdoors"]
    crowd: Literal["popular", "quiet"]
    cuisines: list[str] | None = None
    avoidedTags: list[str] | None = None
    requiredAccessibility: list[str] | None = None
    preferredAmenities: list[str] | None = None
    preferredMode: Literal["walk", "transit", "rideshare"] | None = None
    costPreference: Literal["cheapest", "balanced", "flexible"] | None = None
    includeTicketed: bool | None = None


class GenerateTrip(BaseModel):
    destination: Label
    stops: list[Label] = Field(max_length=24)
    startDate: date
    endDate: date
    budget: int = Field(gt=0)
    interests: list[str] = Field(max_length=6)
    dietary: list[str] = Field(max_length=5)
    preferences: Preferences

    @model_validator(mode="after")
    def check_dates(self):
        if self.endDate < self.startDate:
            raise ValueError("End date has to be on or after the start date.")
        return self


class Suggestion(BaseModel):
    id: Identifier
    name: str = Field(min_length=1, max_length=400)
    category: str
    summary: str
    priceUsd: float = Field(ge=0, allow_inf_nan=False)
    durationMin: int = Field(gt=0)
    rating: float = Field(ge=0, le=5)


class Replacement(Suggestion):
    kind: Literal["activity", "lunch", "dinner", "stop"]


class Activity(Replacement):
    startTime: str
    endTime: str
    travelMinFromPrevious: int = Field(ge=0)


class DailyForecast(BaseModel):
    highC: float = Field(allow_inf_nan=False)
    precipitationPct: float = Field(ge=0, le=100)
    gustKph: float = Field(ge=0, allow_inf_nan=False)


class Day(BaseModel):
    date: date
    forecast: DailyForecast | None = None
    activities: list[Activity] = Field(max_length=24)
    dayCostUsd: float = Field(ge=0, allow_inf_nan=False)


class Swap(BaseModel):
    dayIndex: int = Field(ge=0)
    activityId: Identifier
    replacement: Replacement


class Itinerary(BaseModel):
    id: Identifier
    destination: Label
    stops: list[Label] = Field(max_length=24)
    startDate: date
    endDate: date
    budgetUsd: int = Field(gt=0)
    totalCostUsd: float = Field(ge=0, allow_inf_nan=False)
    totalTravelMin: int = Field(ge=0)
    days: list[Day] = Field(min_length=1, max_length=5)
    swaps: list[Swap] = Field(max_length=5)
    extras: list[Suggestion] = Field(max_length=10)
    warnings: list[str]
    dataSource: Literal["sample"]
    createdAt: str
    dietary: list[str] = Field(default_factory=list, max_length=5)


@router.get("/destinations/search")
def search_destinations(q: Annotated[str, Query(min_length=1, max_length=200)]):
    query = q.strip().casefold()
    return [name for name in DESTINATIONS if query and query in name.casefold()][:8]


@router.post("/trips/generate")
def generate_trip(body: GenerateTrip):
    candidates = [
        {**place, "title": place["title"].replace("{city}", body.destination),
         "summary": place["summary"].replace("{city}", body.destination)}
        for place in CATALOG
        if place["priceUsd"] <= body.budget and not set(body.dietary).intersection(place["blockedBy"])
    ]
    return {"candidates": candidates, "dataSource": "sample"}


@router.put("/preferences")
def save_preferences(body: Preferences, request: Request):
    with connect() as conn:
        conn.execute(
            """INSERT INTO preferences (owner, payload) VALUES (?, ?)
               ON CONFLICT (owner) DO UPDATE SET payload = excluded.payload""",
            (owner(request), body.model_dump_json(exclude_none=True)),
        )
    return body.model_dump(exclude_none=True)


@router.get("/preferences")
def read_preferences(request: Request):
    with connect() as conn:
        row = conn.execute("SELECT payload FROM preferences WHERE owner = ?", (owner(request),)).fetchone()
    return json.loads(row["payload"]) if row else None


@router.post("/trips", status_code=201)
def save_trip(body: Itinerary, request: Request):
    with connect() as conn:
        conn.execute(
            """INSERT INTO trips (owner, id, payload, updated_at) VALUES (?, ?, ?, ?)
               ON CONFLICT (owner, id) DO UPDATE
               SET payload = excluded.payload, updated_at = excluded.updated_at""",
            (owner(request), body.id, body.model_dump_json(), datetime.now(timezone.utc).isoformat()),
        )
    return body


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
    with connect() as conn:
        row = conn.execute("SELECT payload FROM trips WHERE owner = ? AND id = ?", (owner(request), trip_id)).fetchone()
    if row is None:
        raise HTTPException(404, "Trip not found.")
    return json.loads(row["payload"])


@router.delete("/trips/{trip_id}", status_code=204)
def delete_trip(trip_id: Identifier, request: Request):
    with connect() as conn:
        result = conn.execute("DELETE FROM trips WHERE owner = ? AND id = ?", (owner(request), trip_id))
        if not result.rowcount:
            raise HTTPException(404, "Trip not found.")
    return Response(status_code=204)


class Alternatives(BaseModel):
    dayIndex: int = Field(ge=0)
    activityId: Identifier
    draft: Itinerary | None = None


@router.post("/trips/{trip_id}/alternatives")
def alternatives(trip_id: Identifier, body: Alternatives, request: Request):
    trip = body.draft or Itinerary.model_validate(get_trip(trip_id, request))
    if trip.id != trip_id or body.dayIndex >= len(trip.days):
        raise HTTPException(404, "Trip day not found.")
    target = next((activity for activity in trip.days[body.dayIndex].activities if activity.id == body.activityId), None)
    if target is None:
        raise HTTPException(404, "Activity not found.")
    used = {activity.id for day in trip.days for activity in day.activities}
    used.update(swap.replacement.id for swap in trip.swaps if swap.dayIndex != body.dayIndex)
    candidates = sorted(
        (place for place in CATALOG if place["id"] not in used and place["kind"] == target.kind
         and place["priceUsd"] < target.priceUsd and not set(trip.dietary).intersection(place["blockedBy"])),
        key=lambda place: (place["priceUsd"], -place["rating"]),
    )
    return [
        Replacement(
            **{**place, "name": place["title"].replace("{city}", trip.destination),
               "summary": place["summary"].replace("{city}", trip.destination)}
        )
        for place in candidates
    ]


class RouteRequest(BaseModel):
    places: list[Label] = Field(min_length=2, max_length=25)
    mode: Literal["DRIVE", "WALK", "BICYCLE"] = "DRIVE"


@router.post("/routes")
async def calculate_route(body: RouteRequest):
    key = os.getenv("GOOGLE_ROUTES_API_KEY")
    if not key:
        raise HTTPException(503, "Route estimates require a server-side Google Routes API key.")
    origin, *stops, destination = [{"address": address} for address in body.places]
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(
                "https://routes.googleapis.com/directions/v2:computeRoutes",
                headers={"X-Goog-Api-Key": key, "X-Goog-FieldMask": "routes.distanceMeters,routes.duration"},
                json={"origin": origin, "destination": destination, "intermediates": stops, "travelMode": body.mode},
            )
            response.raise_for_status()
            routes = response.json().get("routes", [])
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "The routing provider could not calculate this route.") from exc
    if not routes:
        raise HTTPException(404, "No route was found between those places.")
    return routes[0]
