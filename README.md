# AI Sports Predictor

A transparent sports analytics dashboard for football, basketball and tennis. The app supports daily sure-odds and accumulator workflows, sport-aware market availability, CSV-backed records, persistent preferences, safe manual bet-slip preparation and honest model/integration status.

## Current integration state

The provider is **apisport-online**, using its server-side REST API for football and basketball fixtures and provider odds data. The adapter normalizes pre-match and live fixtures and markets, validates timestamps, retries transient failures, and never creates synthetic odds. Kickoff and update times are displayed in `SPORTS_TIMEZONE`, which defaults to `Africa/Douala` (Cameroon, UTC+1); freshness comparisons remain in UTC.

The apisport-online credential stays in `APISPORT_KEY` on the backend and is never sent to JavaScript or stored in CSV files.

The provider reports “not configured”, “rate limited”, “no fixtures”, “no usable odds”, stale data and HTTP/authentication failures separately. The dashboard does not convert any of those states into “Live”.

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python run.py
```

Open `http://localhost:3000`.

## Standalone interactive CLI

The repository also includes the archive's interactive apisport-online fixtures CLI:

```bash
python app.py
```

Set `APISPORT_KEY` in `.env`, or use `SPORTS_API_KEY` as a fallback. The CLI reads only live, pre-match and odds data; it does not place bets.

## Test

```bash
pytest -q
```

The data folders are initialized automatically. All generated records are appended to CSV files under `data/`, and known exports are available from the dashboard or `/api/export/{daily|accumulator|odds|history|performance|settings}`.

## Safety notes

Predictions are not guaranteed or risk-free. The application does not calculate accuracy using unresolved matches. It does not store passwords, tokens or authentication secrets in CSV files. A bet is never submitted without a final explicit confirmation, and an unsupported provider falls back to a manual review workflow instead of simulating success.
