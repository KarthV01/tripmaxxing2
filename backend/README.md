# TripMaxxing API

Run from the repository root.

```sh
python -m pip install -r backend/requirements.txt
python -m uvicorn main:app --app-dir backend --reload
```

Open http://127.0.0.1:8000/docs for request and response details. The API exposes
the documented paths directly and also under `/api`, which Vite proxies from
the frontend. Run the frontend with `npm run dev` in `frontend`.

Copy `.env.example` to `.env` if needed. Set `SESSION_SECRET` to a long random
value and keep it stable across restarts and workers. The fallback is a
per-process secret for local testing. Set `FRONTEND_ORIGIN` to the HTTPS origin
for deployed use.

Accounts, saved trips, preferences, and group profiles use SQLite. The default
database is `backend/data/tripmaxxing.db`. Set `TRIPMAXXING_DB` to a path on
persistent storage when deploying. Guest data follows the session cookie and is
transferred on sign-in. Existing unowned group rows remain in SQLite and require
an operator to assign their `groups.owner` to the appropriate account subject.

Destination suggestions and itinerary candidates come from the bundled sample
catalogs. The planner accepts custom destinations. Driving route estimates use
Google Routes and require the server-only `GOOGLE_ROUTES_API_KEY`. Google
sign-in and Maps JavaScript rendering use the separate optional credentials
listed in `.env.example`.
