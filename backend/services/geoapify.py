import math
import os
from dataclasses import dataclass

from pydantic import ValidationError

from planning_models import Mode, Point
from services.http import ProviderError, cached, json_request, remember

BASE = "https://api.geoapify.com"
CATEGORIES = {
    "Art": "entertainment.museum,entertainment.culture.gallery",
    "History": "heritage,entertainment.museum",
    "Outdoors": "leisure.park,natural",
    "Nightlife": "adult.nightclub,entertainment.culture",
    "Shopping": "commercial.shopping_mall,commercial.marketplace",
    "Food": "tourism.attraction",
}
MODES = {"walk": "walk", "transit": "transit", "rideshare": "drive", "bike": "bicycle"}


@dataclass
class Location:
    point: Point
    label: str
    place_id: str | None = None
    country_code: str | None = None


@dataclass
class Route:
    minutes: int
    meters: int
    points: list[Point]


def key():
    return os.getenv("GEOAPIFY_API_KEY") or os.getenv("MAP_PROVIDER_API_KEY")


async def get(client, path, params):
    api_key = key()
    if not api_key:
        raise ProviderError("Geoapify")
    return await json_request(client, "Geoapify", "GET", f"{BASE}/{path}", params={**params, "apiKey": api_key})


async def geocode(client, text, *, autocomplete=False, city=False, bias=None):
    cache_key = ("geo", text.casefold(), autocomplete, city, bias)
    if (hit := cached(cache_key)) is not None:
        return hit
    params = {"text": text, "format": "json", "limit": 8 if autocomplete else 1}
    if city:
        params["type"] = "city"
    if bias:
        params["bias"] = f"proximity:{bias.lng},{bias.lat}"
    path = "autocomplete" if autocomplete else "search"
    data = await get(client, f"v1/geocode/{path}", params)
    locations = []
    for row in data.get("results", []):
        try:
            locations.append(Location(Point(lat=row["lat"], lng=row["lon"]), row["formatted"],
                                      row.get("place_id"), row.get("country_code")))
        except (KeyError, TypeError, ValidationError):
            continue
    return remember(cache_key, locations, 600)


async def get_attractions(client, point, interests, *, nearby=False):
    categories = {"tourism.attraction", "entertainment.museum", "leisure.park"}
    for interest in interests:
        categories.update(CATEGORIES.get(interest, "").split(","))
    categories.discard("")
    return (await get(client, "v2/places", {
        "categories": ",".join(sorted(categories)),
        "filter": f"circle:{point.lng},{point.lat},{3000 if nearby else 18000}",
        "bias": f"proximity:{point.lng},{point.lat}", "limit": 18 if nearby else 50,
    })).get("features", [])


async def get_place_details(client, place_id):
    return (await get(client, "v2/place-details", {"id": place_id, "features": "details"})).get("features", [])


def parse_route(data):
    try:
        feature = data["features"][0]
        properties = feature["properties"]
        geometry = feature["geometry"]
        lines = [geometry["coordinates"]] if geometry["type"] == "LineString" else geometry["coordinates"]
        coordinates = [item for line in lines for item in line]
        stride = max(1, math.ceil(len(coordinates) / 499))
        selected = coordinates[::stride]
        if coordinates and coordinates[-1] != selected[-1]:
            selected.append(coordinates[-1])
        return Route(max(0, math.ceil(float(properties["time"]) / 60)),
                     max(0, round(float(properties["distance"]))),
                     [Point(lat=item[1], lng=item[0]) for item in selected])
    except (KeyError, IndexError, ValueError, TypeError, OverflowError) as exc:
        raise ProviderError("Geoapify route") from exc


async def get_route(client, points: list[Point], mode: Mode):
    if len(points) == 2 and points[0] == points[1]:
        return Route(0, 0, [])
    cache_key = ("route", tuple(points), mode)
    if (hit := cached(cache_key)) is not None:
        return hit
    data = await get(client, "v1/routing", {
        "waypoints": "|".join(f"{point.lat},{point.lng}" for point in points), "mode": MODES[mode],
    })
    return remember(cache_key, parse_route(data), 300)


async def get_distance_matrix(client, points, mode):
    api_key = key()
    if not api_key:
        raise ProviderError("Geoapify")
    locations = [{"location": [point.lng, point.lat]} for point in points]
    return (await json_request(client, "Geoapify", "POST", f"{BASE}/v1/routematrix",
                               params={"apiKey": api_key},
                               json={"mode": MODES[mode], "sources": locations, "targets": locations})).get("sources_to_targets", [])
