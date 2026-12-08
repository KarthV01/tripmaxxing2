# TripMaxxing API

Run from the repository root after copying `.env.example` to `.env` and adding the provider credentials.

```sh
python -m pip install -r backend/requirements.txt
python -m uvicorn main:app --app-dir backend --reload --port 8000
```

In a second terminal, install and run the React frontend.

```sh
cd frontend
npm ci
npm run dev
```

The frontend runs at `http://localhost:5173`. Request and response schemas are at `http://127.0.0.1:8000/docs`. The frontend uses the `/api` prefix in both development and production.

## Configuration

| Variable | Purpose |
| --- | --- |
| `SERPER_API_KEY` | Server-only restaurant, event, and admission-price discovery |
| `GEOAPIFY_API_KEY` | Server-only geocoding, Places, and routing. The previous `MAP_PROVIDER_API_KEY` name is also accepted. |
| `AWS_REGION`, `BEDROCK_MODEL_ID` | Defaults are `us-east-1` and `us.amazon.nova-2-lite-v1:0` |
| `BEDROCK_ENABLED` | Set to `0` to skip Bedrock for offline development or tests |
| `SESSION_SECRET` | Stable signing secret for guest and signed-in sessions |
| `FRONTEND_ORIGIN` | Frontend origin, including HTTPS in production |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` | Existing optional Google sign-in configuration |
| `DATABASE_URL` | Supabase Postgres connection URL on Vercel. Leave empty for local SQLite at `backend/data/tripmaxxing.db` or use `TRIPMAXXING_DB` for a different local file. |

Bedrock uses the AWS SDK credential chain. For local runs, use a configured profile with permission to invoke the selected model. The Vercel backend needs its own AWS identity with the same model permissions. Set provider credentials on the Vercel project for the environments that should use them. [Amazon Nova 2 Lite model and region options](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-nova-2-lite.html)

Vercel uses a persistent Postgres database. The transaction pooler connection supports serverless workloads. The app stores trips in its existing private schema and scopes reads and writes to the trip owner. [Supabase Postgres connections](https://supabase.com/docs/guides/database/connecting-to-postgres)

## Fallbacks

A provider outage can yield a plan with clearly marked sample places and estimated travel times. The planner uses date-specific forecasts where Open-Meteo has them. Scheduled events require a date and start time supported by a listing. Category-based prices and listing prices are estimates in USD. Listings with missing opening hours or dietary data show that status in the itinerary.

## Tests

From `backend`, run `python -m unittest discover -s tests`. From `frontend`, run `npm run build`.
