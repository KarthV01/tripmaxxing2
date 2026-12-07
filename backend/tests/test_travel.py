import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from main import app


class TravelApiTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {
            "TRIPMAXXING_DB": str(Path(directory) / "travel.db"),
            "DATABASE_URL": os.getenv("TRIPMAXXING_TEST_DATABASE_URL", ""),
            "VERCEL": "",
        }))
        self.client = self.enterContext(TestClient(app))

    def test_guest_trip_is_transferred_to_account_and_private(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        self.assertIn("New York City, New York", self.client.get("/api/destinations/search?q=new+york").json())
        preferences = {
            "food": "local", "pace": "packed", "setting": "indoors", "crowd": "quiet",
            "cuisines": ["Italian"], "avoidedTags": ["alcohol"], "includeTicketed": False,
        }
        self.assertEqual(self.client.put("/preferences", json=preferences).status_code, 200)
        self.assertEqual(self.client.get("/preferences").json(), preferences)

        trip = self.client.post("/trips/generate", json={
            "destination": "New York City", "stops": [], "startDate": "2026-12-10", "endDate": "2026-12-10",
            "budget": 100, "interests": ["Art"], "dietary": ["Vegan"], "preferences": preferences,
        })
        self.assertEqual(trip.status_code, 200, trip.text)
        candidates = trip.json()["candidates"]
        self.assertTrue(candidates)
        by_id = {place["id"]: place for place in candidates}
        self.assertIs(by_id["art-museum"]["ticketed"], True)
        self.assertIs(by_id["city-park"]["ticketed"], False)
        self.assertEqual(by_id["late-bar"]["tags"], ["alcohol"])
        self.assertTrue(all("Vegan" not in place["blockedBy"] and place["priceUsd"] <= 100 for place in candidates))
        place = max((p for p in candidates if p["kind"] == "activity"), key=lambda p: p["priceUsd"])
        activity = {**place, "name": place["title"], "startTime": "09:30", "endTime": "11:30", "travelMinFromPrevious": 0}
        itinerary = {
            "id": "trip-test", "destination": "New York City", "stops": [], "startDate": "2026-12-10",
            "endDate": "2026-12-10", "budgetUsd": 100, "totalCostUsd": place["priceUsd"], "totalTravelMin": 0,
            "days": [{"date": "2026-12-10", "activities": [activity], "dayCostUsd": place["priceUsd"]}],
            "swaps": [], "extras": [], "warnings": [], "dataSource": "sample", "createdAt": "2026-12-06T10:00:00Z",
            "dietary": ["Vegan"],
        }
        forecast = {"highC": 14, "precipitationPct": 80, "gustKph": 25}
        itinerary["days"][0]["forecast"] = forecast
        self.assertEqual(self.client.post("/trips", json=itinerary).status_code, 201)
        alternatives = self.client.post("/trips/trip-test/alternatives", json={"dayIndex": 0, "activityId": place["id"]})
        self.assertEqual(alternatives.status_code, 200, alternatives.text)
        self.assertTrue(alternatives.json())
        self.assertTrue(all(option["priceUsd"] < place["priceUsd"] for option in alternatives.json()))

        credentials = {"email": "maya@example.com", "password": "long unique password"}
        self.assertEqual(self.client.post("/auth/register", json={**credentials, "name": "Maya"}).status_code, 201)
        self.assertEqual(self.client.get("/preferences").json(), preferences)
        saved_trip = self.client.get("/trips/trip-test")
        self.assertEqual(saved_trip.status_code, 200)
        self.assertEqual(saved_trip.json()["days"][0]["forecast"], forecast)
        self.client.post("/auth/logout")
        self.assertEqual(self.client.get("/trips").json(), [])
        self.assertEqual(self.client.get("/trips/trip-test").status_code, 404)
        self.assertEqual(self.client.post("/auth/login", json=credentials).status_code, 200)
        self.assertEqual(self.client.get("/trips").json()[0]["id"], "trip-test")
        self.assertEqual(self.client.delete("/trips/trip-test").status_code, 204)
        self.assertEqual(self.client.get("/trips/trip-test").status_code, 404)

    def test_routes_calls_provider(self):
        provider_response = httpx.Response(
            200, json={"routes": [{"distanceMeters": 12000, "duration": "900s"}]},
            request=httpx.Request("POST", "https://routes.googleapis.com/directions/v2:computeRoutes"),
        )
        with patch.dict(os.environ, {"GOOGLE_ROUTES_API_KEY": "test"}):
            with patch("travel.httpx.AsyncClient.post", return_value=provider_response) as provider:
                response = self.client.post("/api/routes", json={"places": ["Boston", "Cambridge"]})
        self.assertEqual(response.json(), {"distanceMeters": 12000, "duration": "900s"})
        self.assertEqual(provider.call_args.kwargs["json"]["destination"], {"address": "Cambridge"})
