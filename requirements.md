# AI Sports Predictor — Product Requirements

## Product
A responsive sports analytics dashboard for football, basketball and tennis. It generates only WIN, DRAW, BTTS, GOAL OVER and GOAL UNDER markets, with sport-specific availability validation.

## Data integrity
- Predictions require verified odds and match availability.
- The UI distinguishes model probability, market-implied probability, confidence and expected value.
- The current build includes a clearly labeled demo provider fixture because no authorized 1xBet API credentials were supplied. It must never be presented as live 1xBet data.
- Suspended, cancelled or unverifiable matches are excluded.

## Prediction modes
- Daily Sure Odds: strongest individual selection around a configurable target, default 2.90.
- Accumulator: multiple unique matches around a configurable combined target, default 8.00.
- Odds tolerance, minimum probability and preferred mode persist in CSV settings.

## Records and exports
Application records use append-only CSV files under `data/`, with timestamps, match IDs, odds source, market, probabilities and outcomes when available. Passwords, tokens and secrets must never enter CSV files.

## Integrations
1xBet and WhatsApp are integration boundaries. When credentials or an officially authorized endpoint are not configured, the app exposes safe configuration/status flows and manual bet-slip export rather than simulating success.

## Safety and transparency
The product must not describe predictions as guaranteed or risk-free, and must not place a bet without final explicit user confirmation. Unresolved matches are excluded from accuracy statistics.
