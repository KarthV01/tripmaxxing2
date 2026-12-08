from __future__ import annotations

from datetime import date, datetime, time
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,80}$")]
Mode = Literal["walk", "transit", "rideshare", "bike"]
Kind = Literal["activity", "lunch", "dinner", "stop"]


class Preferences(BaseModel):
    food: Literal["local", "iconic"]
    pace: Literal["relaxed", "balanced", "packed"]
    setting: Literal["indoors", "outdoors"]
    crowd: Literal["popular", "quiet"]
    cuisines: list[Label] | None = Field(default=None, max_length=20)
    avoidedTags: list[Label] | None = Field(default=None, max_length=40)
    requiredAccessibility: list[Label] | None = Field(default=None, max_length=20)
    preferredAmenities: list[Label] | None = Field(default=None, max_length=20)
    preferredMode: Mode | None = None
    costPreference: Literal["cheapest", "balanced", "flexible"] | None = None
    includeTicketed: bool | None = None
    variety: Literal["focused", "mixed"] = "mixed"
    openToSpontaneous: bool = True


class GenerateTrip(BaseModel):
    destination: Label
    stops: list[Label] = Field(default_factory=list, max_length=24)
    startDate: date
    endDate: date
    budget: int = Field(gt=0, le=1_200_000)
    travelers: int = Field(default=1, ge=1, le=12)
    dayStart: time = time(9, 30)
    dayEnd: time = time(21)
    interests: list[Label] = Field(default_factory=list, max_length=6)
    dietary: list[Label] = Field(default_factory=list, max_length=5)
    preferences: Preferences

    @field_validator("stops")
    @classmethod
    def unique_stops(cls, values):
        unique = {}
        for value in values:
            unique.setdefault(value.casefold(), value)
        return list(unique.values())

    @model_validator(mode="after")
    def check_schedule(self):
        if self.endDate < self.startDate:
            raise ValueError("End date has to be on or after the start date.")
        for clock in (self.dayStart, self.dayEnd):
            if clock.tzinfo or clock.second or clock.microsecond:
                raise ValueError("Day start and end must be local times in HH:MM.")
        if minutes(self.dayEnd) - minutes(self.dayStart) < 60:
            raise ValueError("The daily time window must span at least one hour.")
        return self


def minutes(clock: time) -> int:
    return clock.hour * 60 + clock.minute


class Point(BaseModel, frozen=True):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class Suggestion(BaseModel):
    id: Identifier
    name: str = Field(min_length=1, max_length=400)
    category: str
    summary: str
    priceUsd: float = Field(ge=0, allow_inf_nan=False)
    durationMin: int = Field(gt=0)
    rating: float | None = Field(default=None, ge=0, le=5)
    location: Point | None = None
    address: str | None = None
    source: Literal["sample", "geoapify", "serper", "user"] = "sample"
    sourceUrl: str | None = None
    priceSourceUrl: str | None = None
    priceIsEstimated: bool = True
    dietaryStatus: Literal["verified", "unverified"] | None = None
    hoursVerified: bool = False
    opensAt: time | None = None
    closesAt: time | None = None
    eventStart: datetime | None = None
    eventEnd: datetime | None = None


class Replacement(Suggestion):
    kind: Kind


class Candidate(Suggestion):
    kind: Literal["activity", "meal", "stop"]
    mealSlot: Literal["lunch", "dinner"] | None = None
    interests: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    cuisines: list[str] = Field(default_factory=list)
    dietary: list[str] = Field(default_factory=list)
    blockedBy: list[str] = Field(default_factory=list)
    accessibility: list[str] = Field(default_factory=list)
    amenities: list[str] = Field(default_factory=list)
    foodStyle: Literal["local", "iconic"] | None = None
    crowd: Literal["quiet", "popular"] | None = None
    setting: Literal["indoors", "outdoors"] | None = None
    ticketed: bool | None = None
    providerRef: str | None = None
    openingHours: str | None = None
    preferenceScore: float | None = Field(default=None, ge=0, le=1)


class Activity(Replacement):
    startTime: str
    endTime: str
    travelMinFromPrevious: int = Field(ge=0)
    travelIsEstimated: bool = True
    route: list[Point] = Field(default_factory=list, max_length=500)


class DailyForecast(BaseModel):
    highC: float = Field(allow_inf_nan=False)
    precipitationPct: float = Field(ge=0, le=100)
    gustKph: float = Field(ge=0, allow_inf_nan=False)
    lowC: float | None = Field(default=None, allow_inf_nan=False)
    weatherCode: int | None = None


class Day(BaseModel):
    date: date
    forecast: DailyForecast | None = None
    outfit: str | None = None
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
    dataSource: Literal["sample", "live", "mixed"]
    createdAt: str
    dietary: list[str] = Field(default_factory=list, max_length=5)
    travelers: int = Field(default=1, ge=1, le=12)
    location: Point | None = None
    transport: Mode | None = None
    summary: str | None = None
    groupName: str | None = None
    planningRequest: GenerateTrip | None = None
