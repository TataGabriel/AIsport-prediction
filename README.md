# AI Sports Predictor

A transparent sports analytics dashboard for football, basketball and tennis. The app supports daily sure-odds and accumulator workflows, sport-aware market availability, CSV-backed records, persistent preferences, safe manual bet-slip preparation and honest model/integration status.

## Current integration state

The default provider is **OddsPapi**, using its server-side v4 REST API for 1xBet fixture and odds data. The adapter supports football, basketball and tennis, normalizes pre-match and live fixtures and markets, validates timestamps, retries transient failures, and never creates synthetic odds. Kickoff and update times are displayed in `SPORTS_TIMEZONE`, which defaults to `Africa/Douala` (Cameroon, UTC+1); freshness comparisons remain in UTC. API-Sports remains available only when `SPORTS_API_PROVIDER=api-sports` is explicitly selected.

OddsPapi's official free plan is limited to 250 requests per month and currently documents pre-game REST access. Live odds are therefore treated as optional account capability and are not claimed by the application unless the provider response supplies them. OddsPapi credentials stay in `ODDSPAPI_KEY` on the backend and are never sent to JavaScript or stored in CSV files.

The provider reports “not configured”, “rate limited”, “no fixtures”, “no 1xBet odds”, stale data and HTTP/authentication failures separately. The dashboard does not convert any of those states into “Live”.

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python run.py
```

Open `http://localhost:3000`.

## Test

```bash
pytest -q
```

The data folders are initialized automatically. All generated records are appended to CSV files under `data/`, and known exports are available from the dashboard or `/api/export/{daily|accumulator|odds|history|performance|settings}`.

## Safety notes

Predictions are not guaranteed or risk-free. The application does not calculate accuracy using unresolved matches. It does not store passwords, tokens or authentication secrets in CSV files. A bet is never submitted without a final explicit confirmation, and an unsupported provider falls back to a manual review workflow instead of simulating success.
