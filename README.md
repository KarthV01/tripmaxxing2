# TripMaxxing

**Plan smarter. Travel better.**

TripMaxxing is a personalized travel planner that turns a traveler's destination, dates, budget, interests, dietary needs, and preferred pace into a practical day-by-day itinerary.

## What TripMaxxing will do

- Build a schedule of attractions, restaurants, and activities that fits the user's available time.
- Keep estimated activity and food costs within the user's trip budget.
- Recommend places based on interests, ratings, dietary needs, and travel pace.
- Arrange stops in a sensible order and show approximate travel times.
- Display estimated costs, opening hours, booking needs, and map links for each stop.
- Suggest lower-cost alternatives when the user wants to save money.
- Let the user swap an activity or regenerate the plan when preferences change.
- Provide weather-aware guidance and simple outfit suggestions.
- Offer alternative activities for spontaneous changes during the trip.

## Initial experience

The first version will plan one- to three-day trips in New York City using curated sample travel data. Users will be able to change their budget or preferences and receive a newly generated itinerary with updated schedules, costs, and alternatives.

Email accounts, optional Google sign-in, saved trips, quiz preferences, and groups are backed by the FastAPI service. The planner uses sample activity data. The itinerary map uses Leaflet, OpenStreetMap tiles, and Photon place lookup. Driving route estimates use the optional Google Routes key. See the [backend setup guide](backend/README.md).

The planner looks up the destination with Photon and uses its coordinates to fetch daily Open-Meteo forecasts. High precipitation probability, strong wind gusts, and temperature extremes lower the ranking of outdoor options. Trips can still be planned when forecasts are unavailable. Configured driving estimates contribute to scheduled stop travel time.

