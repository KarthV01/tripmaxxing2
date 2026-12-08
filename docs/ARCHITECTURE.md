# TripMaxxing architecture

React and TypeScript collect trip details and preferences, render the itinerary and Leaflet map, and rank eligible alternatives for comparison. FastAPI orchestrates provider calls and schedules the trip. SQLite stores local accounts, profiles, and itineraries. Vercel uses the existing Supabase Postgres connection. Itineraries, route geometry, and weather are stored as JSON with the trip owner.

## Planning pipeline

1. `travel.py` accepts the request, resolves the session owner, and calls `planner.py`. Group generation combines interests and restrictions, takes the overlap of dates and hours, and caps per-person spending at the lowest member budget.
2. `planner.py` geocodes the destination with Geoapify and fetches attractions, restaurants, event search results, and weather concurrently. It searches admission prices for a small shortlist and keeps a short, bounded candidate cache so budget changes can reuse discovery.
3. `normalizer.py` converts Geoapify and Serper results into candidates with source, position, price, duration, dietary evidence, and availability. It removes duplicates and checks Bedrock event extraction against the original search snippets. Prices are accepted only when the evidence identifies the venue and supports a USD admission amount.
4. `optimizer.py` ranks candidates by preference fit, rating, affordability, travel, and weather. It uses available signals and enforces the daily time window, group budget, known incompatibilities and opening hours, fixed event timing, accessibility requirements, and duplicate prevention.
5. The planner fetches Geoapify routes for selected legs, reapplies the schedule constraints with reported travel times, and drops activities that no longer fit. Distance-based estimates cover routing gaps. Bedrock can explain the final plan and suggest clothing based on its forecasts.
6. FastAPI saves the finalized itinerary. Comparisons use eligible, cheaper candidates. A swap is rerouted and rechecked before persistence. Regeneration and swaps use a saved version check to avoid overwriting concurrent trip updates.

## API routes

All application routes are available directly or under `/api`.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/health` | Status |
| GET | `/destinations/search`, `/destinations/locate` | Autocomplete and coordinates |
| POST | `/trips/generate`, `/groups/{id}/generate` | Generate and save an itinerary |
| GET | `/trips`, `/trips/{id}` | List or open saved itineraries |
| POST | `/trips` | Save an existing or legacy itinerary |
| DELETE | `/trips/{id}` | Delete a saved itinerary |
| POST | `/trips/{id}/regenerate` | Replan the saved request with an optional updated budget |
| POST | `/trips/{id}/alternatives`, `/trips/{id}/swap` | Compare or apply cheaper replacements |
| POST | `/trips/{id}/nearby` | Find options near a location within the remaining budget |
| POST | `/routes` | Estimate travel between destination or stop labels |
| GET, PUT | `/preferences` | Read or update quiz preferences |
| GET, POST, PUT, DELETE | `/groups` and group-specific routes | Manage traveler profiles |

`budget` and `totalCostUsd` cover activities and meals for all travelers. Each activity's `priceUsd` is per person. The planner currently schedules up to five days, flags unavailable forecasts, and marks pricing and travel estimates. Guests and signed-in users can both generate trips. Existing saved itineraries remain readable.
