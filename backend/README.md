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

On Vercel, set `DATABASE_URL` to the Supabase transaction pooler URI and set a
stable `SESSION_SECRET` in the backend environment. The backend initializes its
tables in the `tripmaxxing` Postgres schema on startup. The connection role needs
permission to create that schema on the first deployment. Keep the connection
string server-side. After deploying, check that `/api/health` returns JSON and
that `/group` loads directly.

Local development without `DATABASE_URL` uses `backend/data/tripmaxxing.db`.
Set `TRIPMAXXING_DB` to use a different local file. Switching to Postgres starts
with an empty database. Existing SQLite records stay in the original file.
Guest data follows the session cookie and transfers on sign-in.

Destination suggestions and itinerary candidates come from the bundled sample
catalogs. The planner accepts custom destinations. Driving route estimates use
Google Routes and require the server-only `GOOGLE_ROUTES_API_KEY`. Google
sign-in uses the separate optional credentials listed in `.env.example`.
