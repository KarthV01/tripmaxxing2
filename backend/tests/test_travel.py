import os
import tempfile
import unittest
from collections import OrderedDict
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app
from planning_models import Point
from services.geoapify import Location, Route


PREFERENCES = {"food": "local", "pace": "packed", "setting": "indoors", "crowd": "quiet"}
TRIP = {
    "destination": "New York City", "stops": [], "startDate": "2026-12-10", "endDate": "2026-12-10",
    "budget": 100, "interests": ["Art"], "dietary": ["Vegan"], "preferences": PREFERENCES,
}


class TravelApiTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {
            "TRIPMAXXING_DB": str(Path(directory) / "travel.db"),
            "DATABASE_URL": os.getenv("TRIPMAXXING_TEST_DATABASE_URL", ""),
            "VERCEL": "", "GEOAPIFY_API_KEY": "", "MAP_PROVIDER_API_KEY": "", "SERPER_API_KEY": "", "BEDROCK_ENABLED": "0",
        }))
        self.client = self.enterContext(TestClient(app))
        self.enterContext(patch("services.http._cache", OrderedDict()))

    def test_guest_trip_is_transferred_to_account_and_private(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        self.assertIn("New York City, New York", self.client.get("/api/destinations/search?q=new+york").json())
        preferences = {**PREFERENCES, "cuisines": ["Italian"], "avoidedTags": ["alcohol"], "includeTicketed": False}
        self.assertEqual(self.client.put("/preferences", json=preferences).status_code, 200)
        self.assertEqual(self.client.get("/preferences").json(), preferences)

        response = self.client.post("/trips/generate", json={**TRIP, "preferences": preferences})
        self.assertEqual(response.status_code, 200, response.text)
        trip = response.json()
        self.assertEqual(trip["dataSource"], "sample")
        self.assertTrue(trip["days"][0]["activities"])
        self.assertNotIn("art-museum", [item["id"] for item in trip["days"][0]["activities"]])
        self.assertLessEqual(trip["totalCostUsd"], 100)
        self.assertEqual(self.client.get(f"/trips/{trip['id']}").json(), trip)

        credentials = {"email": "maya@example.com", "password": "long unique password"}
        self.assertEqual(self.client.post("/auth/register", json={**credentials, "name": "Maya"}).status_code, 201)
        self.assertEqual(self.client.get("/preferences").json(), preferences)
        self.assertEqual(self.client.get(f"/trips/{trip['id']}").json(), trip)
        self.client.post("/auth/logout")
        self.assertEqual(self.client.get("/trips").json(), [])
        self.assertEqual(self.client.get(f"/trips/{trip['id']}").status_code, 404)
        self.assertEqual(self.client.post("/auth/login", json=credentials).status_code, 200)
        self.assertEqual(self.client.get("/trips").json()[0]["id"], trip["id"])
        self.assertEqual(self.client.delete(f"/trips/{trip['id']}").status_code, 204)
        self.assertEqual(self.client.get(f"/trips/{trip['id']}").status_code, 404)

    def test_regenerate_and_swap_preserve_constraints_and_saved_version(self):
        response = self.client.post("/api/trips/generate", json=TRIP)
        self.assertEqual(response.status_code, 200, response.text)
        trip = response.json()
        self.assertTrue(trip["swaps"])
        swap = trip["swaps"][0]
        target = {"dayIndex": swap["dayIndex"], "activityId": swap["activityId"]}
        path = f"/api/trips/{trip['id']}"
        candidates = self.client.post(f"{path}/alternatives", json=target)
        self.assertEqual(candidates.status_code, 200, candidates.text)
        self.assertIn(swap["replacement"]["id"], {item["id"] for item in candidates.json()})
        applied = self.client.post(f"{path}/swap", json={**target, "replacementId": swap["replacement"]["id"]})
        self.assertEqual(applied.status_code, 200, applied.text)
        self.assertLess(applied.json()["totalCostUsd"], trip["totalCostUsd"])
        self.assertEqual(self.client.get(path).json(), applied.json())
        regenerated = self.client.post(f"{path}/regenerate", json={"budget": 35})
        self.assertEqual(regenerated.status_code, 200, regenerated.text)
        self.assertEqual(regenerated.json()["id"], trip["id"])
        self.assertLessEqual(regenerated.json()["totalCostUsd"], 35)
        self.assertEqual(self.client.get(path).json(), regenerated.json())

    def test_routes_resolves_stops_with_origin_bias(self):
        new_york = Location(Point(lat=40.71, lng=-74), "New York City")
        brooklyn = Location(Point(lat=40.69, lng=-73.99), "Brooklyn Heights")
        route = Route(15, 4100, [new_york.point, brooklyn.point])
        with patch.dict(os.environ, {"GEOAPIFY_API_KEY": "test"}), \
                patch("services.geoapify.geocode", side_effect=[[new_york], [brooklyn]]) as lookup, \
                patch("services.geoapify.get_route", return_value=route) as provider:
            response = self.client.post("/api/routes", json={"places": ["New York City", "Brooklyn Heights"]})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {"distanceMeters": 4100, "duration": "900s", "coordinates": [
            new_york.point.model_dump(), brooklyn.point.model_dump(),
        ]})
        self.assertEqual(lookup.call_args.kwargs["bias"], new_york.point)
        self.assertEqual(provider.call_args.args[1:], ([new_york.point, brooklyn.point], "rideshare"))
