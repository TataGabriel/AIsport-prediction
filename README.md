# AI Sports Predictor

A transparent sports analytics dashboard for football and basketball. The app supports daily sure-odds and accumulator workflows, sport-aware market availability, CSV-backed records, persistent preferences, safe manual bet-slip preparation and honest model/integration status.

## Current integration state

The app uses **API-Sports** for football and basketball fixtures, statistics and odds. A live status is shown only after a successful provider response and valid, fresh 1xBet odds timestamps. No demo odds are used.

## API-Sports setup

1. Copy `.env.example` to `.env`.
2. Set `SPORTS_API_KEY` to the API-Sports key. Keep it server-side only.
3. The backend sends the key as `x-apisports-key`.
4. Use the defaults:

```dotenv
SPORTS_API_PROVIDER=api-sports
SPORTS_API_KEY=
SPORTS_API_TIMEOUT_SECONDS=10
FOOTBALL_API_BASE_URL=https://v3.football.api-sports.io
BASKETBALL_API_BASE_URL=https://v1.basketball.api-sports.io
SPORTS_API_USE_FOR_STATISTICS=true
SPORTS_API_USE_FOR_ODDS=true
SPORTS_API_BOOKMAKER=1xBet
```

Tennis is not supported. Suspended, cancelled, missing, stale or unverifiable odds are rejected. The manual bet-slip refreshes odds, but never places a bet. Never put the key in JavaScript, CSV files or Git.

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python run.py
```

Open `http://localhost:3000`.

## Netlify preview

Netlify publishes the static dashboard from `frontend/`. The Python/FastAPI backend is separate and is not deployed by the static site configuration. Without a backend serving `/api/*`, the dashboard opens but reports that live odds, predictions, saves and exports are unavailable.

## Test

```bash
pytest -q
```

The data folders are initialized automatically. All generated records are appended to CSV files under `data/`, and known exports are available from the dashboard or `/api/export/{daily|accumulator|odds|history|performance|settings}`.

## Safety notes

Predictions are not guaranteed or risk-free. The application does not calculate accuracy using unresolved matches. It does not store passwords, tokens or authentication secrets in CSV files. A bet is never submitted without a final explicit confirmation, and an unsupported provider falls back to a manual review workflow instead of simulating success.
