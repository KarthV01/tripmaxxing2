# TripMaxxing

TripMaxxing builds day-by-day itineraries from trip dates, interests, dietary needs, preferred pace, and an activity and meal budget. It works for solo trips and for groups with saved traveler profiles.

- Geoapify locates destinations, finds attractions, and routes between scheduled stops. Leaflet displays the stops and routes on OpenStreetMap.
- Serper finds restaurants, dated events, admission prices, and links to venue and ticket listings.
- Open-Meteo provides daily forecasts. Bedrock helps interpret search results, match preferences, and summarize the finalized schedule.
- The planner enforces budget, daily hours, known opening hours and dietary exclusions, and fixed event times. Travelers can regenerate at a different budget, compare cheaper replacements, or search near a neighborhood or landmark.
- Itineraries save automatically to the current session or account. SQLite supports local runs and Supabase Postgres backs the Vercel deployment.

See the [backend setup guide](backend/README.md) for local commands and provider configuration, and the [architecture](docs/ARCHITECTURE.md) for the planning flow and API.
