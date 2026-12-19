"""Scheduled notification hooks.

The production deployment can register `send_daily_prediction` with APScheduler
for Monday-Friday at 09:00. It remains a no-op until WhatsApp Cloud API status is
configured and a duplicate-delivery key is persisted.
"""


def send_daily_prediction() -> dict[str, str]:
    return {"status": "skipped", "reason": "WhatsApp Cloud API is not configured"}
