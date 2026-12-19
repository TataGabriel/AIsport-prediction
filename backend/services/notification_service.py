from backend.integrations.whatsapp import status


def send_daily_notification(_prediction: dict) -> dict[str, str]:
    current = status()
    if current["status"] != "CONFIGURED":
        return {"status": "skipped", "reason": current["detail"]}
    return {"status": "pending", "reason": "Implement authorized WhatsApp Cloud API delivery with duplicate key persistence."}
