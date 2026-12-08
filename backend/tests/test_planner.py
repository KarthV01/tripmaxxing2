from datetime import date, datetime, time
from unittest import TestCase

from normalizer import admission, deduped, event_evidence, opening_windows, restaurants, search_results
from optimizer import Visit, day_cost, pack, plan_day
from planning_models import Candidate, GenerateTrip, Point, Preferences
from services.bedrock import EventEvidence, EventExtraction
from services.geoapify import Route


DAY = date(2026, 12, 10)


def candidate(id, **details):
    return Candidate(**{"id": id, "name": id, "category": "Test", "summary": "Example", "kind": "activity",
                        "priceUsd": 12, "durationMin": 60, "ticketed": False, **details})


def request(**settings):
    return GenerateTrip(**{
        "destination": "New York City", "startDate": DAY, "endDate": DAY, "budget": 60, "travelers": 2,
        "dayStart": time(10), "dayEnd": time(16), "dietary": ["Vegan"],
        "preferences": Preferences(food="local", pace="balanced", setting="indoors", crowd="quiet"), **settings,
    })


class PlannerTests(TestCase):
    def test_group_budget_opening_hours_dietary_and_actual_routing(self):
        venue = candidate("museum", openingHours="Th 10:30-12:00")
        meal = candidate("vegan", kind="meal", dietary=["Vegan"], source="serper")
        blocked = candidate("incompatible", kind="meal", blockedBy=["Vegan"], priceUsd=0)
        closed = candidate("closed", openingHours="Th off", priceUsd=0)
        trip = request()
        visits = plan_day([venue, meal, blocked, closed, venue], trip, DAY, trip.budget, None, set(), None)
        activities, failed = pack(visits, trip, DAY, {("museum", "vegan"): Route(35, 0, [])})
        self.assertIsNone(failed)
        self.assertEqual([item.id for item in activities], ["museum", "vegan"])
        self.assertEqual(activities[0].startTime, "10:30")
        self.assertEqual(activities[1].startTime, "12:05")
        self.assertEqual(activities[1].travelMinFromPrevious, 35)
        self.assertEqual(activities[1].dietaryStatus, "verified")
        self.assertEqual(day_cost(activities, trip.travelers), 48)
        self.assertEqual(pack(visits, trip, DAY, {("museum", "vegan"): Route(250, 0, [])})[1], 1)
        self.assertEqual(opening_windows("Fr-Mo 09:00-15:00; Th off", DAY), [])
        self.assertIsNone(opening_windows("PH 10:00-12:00", DAY))

    def test_event_requires_supported_date_time_and_venue(self):
        data = {"organic": [{"title": "Winter Concert at Town Hall", "snippet": "December 10, 2026 at 2:00 PM",
                            "link": "https://example.com/concert"}]}
        results = search_results(data)
        event = EventEvidence(resultIndex=0, name="Winter Concert", venue="Town Hall", start="2026-12-10T14:00:00",
                              dateQuote="December 10, 2026", timeQuote="2:00 PM")
        unsupported = event.model_copy(update={"start": datetime(2026, 12, 10, 15)})
        self.assertEqual(len(list(event_evidence(data, results, EventExtraction(events=[event, unsupported])))), 1)
        trip = request()
        concert = candidate("concert", eventStart=event.start, ticketed=True)
        activities, failed = pack([Visit(concert, "activity")], trip, DAY)
        self.assertIsNone(failed)
        self.assertEqual(activities[0].startTime, "14:00")
        self.assertEqual(pack([Visit(concert, "activity")], trip, date(2026, 12, 11))[1], 0)
        explicit = {"organic": [{"title": "Winter Concert | Tickets", "link": "https://example.com/concert",
                                  "snippet": "December 10, 2026 at 2:00 PM ? Venue: Town Hall"}]}
        self.assertEqual(list(event_evidence(explicit, search_results(explicit), None))[0][:4],
                         ("Winter Concert", "Town Hall", "https://example.com/concert", event.start))

    def test_price_currency_deduplication_and_unverified_diet(self):
        data = {"organic": [{"title": "Town Museum", "snippet": "General admission $26.00 per adult",
                            "link": "https://example.com/prices"}]}
        self.assertEqual(admission(data, "Town Museum", "us"), (26, "https://example.com/prices"))
        self.assertIsNone(admission(data, "Town Museum", "ca"))
        rows = [{"title": "Green Table", "category": "Restaurant", "latitude": 40.72, "longitude": -74.01},
                {"title": "Green Table", "category": "Vegan restaurant", "latitude": 40.72, "longitude": -74.01}]
        first, second = list(restaurants(rows, Point(lat=40.72, lng=-74.01)))
        self.assertEqual(first.dietaryStatus, "unverified")
        self.assertIn("Vegan", second.dietary)
        self.assertEqual(len(deduped([first, second])), 1)
