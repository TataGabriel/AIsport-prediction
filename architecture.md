# AI Sports Predictor — Architecture & Design

## Architecture
- **Backend:** FastAPI application served by Uvicorn from `backend/main.py`.
- **Frontend:** semantic HTML, CSS and vanilla JavaScript with Chart.js for the performance chart.
- **Persistence:** append-only CSV services under `data/`; SQLite is intentionally not required for the current single-user demo.
- **Integrations:** `backend/integrations/api_sports_provider.py` is the live provider boundary. It authenticates server-side with `x-apisports-key`, reads football and basketball fixtures and 1xBet odds, and rejects missing or stale data. Tennis is disabled.
- **Runtime:** one Python service serves `/api/*` and the static frontend. The dev command honors `PORT` and listens on `0.0.0.0`.
- **Validation:** Python unit tests cover market rules, accumulator math and CSV persistence.

## Design direction
Three possible styles were considered: **Nightline Terminal** — an operations console with luminous status rails (0.07); **Stadium Ledger** — editorial sports intelligence with scorecard typography (0.06); **Signal Room** — a dark, high-contrast prediction workspace with cool blue data surfaces and mint signal accents (0.05). Chosen: **Signal Room**.

### Design Movement
Signal Room blends control-room interfaces with premium sports broadcast graphics: crisp geometry, restrained glow and information density without clutter.

### Core Principles
1. Make data confidence visible before the action.
2. Use hierarchy and whitespace to separate signal from context.
3. Treat unavailable integrations as a clear product state, never as a hidden failure.
4. Make every prediction traceable to a timestamp and odds source.

### Color Philosophy
Midnight navy creates a calm analytical base. Electric blue marks the active workspace and data actions. Mint is reserved for verified/positive signal; amber flags review states. Red is used only for blocking or unavailable states.

### Layout Paradigm
A persistent left rail anchors navigation while the main canvas uses a wide “signal first” hero row, a two-column analysis split and an activity rail. It is intentionally asymmetric rather than a centered card grid.

### Signature Elements
- Vertical live-status rail with a pulsing provider indicator.
- Large odds numerals paired with thin probability bars.
- Small uppercase “field notes” labels for provenance, timestamps and integration states.

### Interaction Philosophy
Actions explain their consequences. Refresh updates odds state; “Set my bet” only prepares a manual slip and the final confirmation stays explicit. Settings save immediately and surface the saved timestamp.

### Animation
Use 180–240ms ease-out transitions for navigation and cards. Keep motion functional: signal dots pulse slowly, bars animate on first render, and no decorative looping motion competes with the prediction.

### Typography System
Use Inter for the interface and IBM Plex Mono for odds, timestamps and technical labels. Headings are bold and compact; body copy is relaxed with muted text for secondary context.

### Brand Essence
A transparent prediction workspace for disciplined sports bettors who want model signal without hidden odds or fake certainty. Personality: precise, composed, candid.

### Brand Voice
Headlines state the signal: “Today’s strongest verified edge.” CTAs are direct: “Refresh odds” and “Review bet slip.” Avoid guarantees and hype.

### Wordmark & Logo
A compact “AS” monogram inside a split-ring signal mark, paired with the AI SPORTS wordmark. In the UI it appears as a two-letter mark with a diagonal blue/mint split.

### Signature Brand Color
Signal blue `#4D7CFE`, used sparingly for active navigation, primary actions and verified data links.
