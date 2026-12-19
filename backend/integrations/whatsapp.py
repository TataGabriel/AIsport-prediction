"""WhatsApp Cloud API boundary.

Credentials are intentionally read from environment/secret storage at runtime.
This module never writes access tokens or phone numbers to CSV records.
"""

import os


def status() -> dict[str, str]:
    configured = bool(os.getenv("WHATSAPP_PHONE_NUMBER_ID") and os.getenv("WHATSAPP_ACCESS_TOKEN"))
    return {"status": "CONFIGURED" if configured else "NOT CONFIGURED", "detail": "Ready for authorized Cloud API delivery" if configured else "Add WhatsApp Cloud API values through secure environment settings"}
