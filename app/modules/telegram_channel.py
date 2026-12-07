"""Telegram Bot API channel adapter for omnichannel customer conversations."""
from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request
from typing import Any

_logger = logging.getLogger("eaics.telegram")


def is_configured() -> bool:
    return bool(os.getenv("TELEGRAM_BOT_TOKEN", "").strip())


def verify_webhook_secret(header_secret: str | None) -> bool:
    expected = os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip()
    if not expected:
        return True
    return bool(header_secret and header_secret.strip() == expected)


def parse_update(payload: dict[str, Any]) -> dict[str, Any] | None:
    """Extract normalized inbound message fields from a Telegram Update JSON."""
    msg = payload.get("message") or payload.get("edited_message")
    if not isinstance(msg, dict):
        return None
    text = (msg.get("text") or msg.get("caption") or "").strip()
    if not text:
        return None
    chat = msg.get("chat") or {}
    sender = msg.get("from") or {}
    chat_id = str(chat.get("id") or "")
    sender_id = str(sender.get("id") or chat_id)
    username = sender.get("username") or sender.get("first_name") or sender_id
    message_id = msg.get("message_id")
    if not chat_id or message_id is None:
        return None
    return {
        "chat_id": chat_id,
        "sender_id": sender_id,
        "from_handle": f"tg:{username}",
        "provider_message_id": f"tg-{chat_id}-{message_id}",
        "text": text,
    }


def send_message(chat_id: str, text: str, timeout_s: float = 8.0) -> dict[str, Any]:
    """Send an outbound reply via Telegram Bot API when TELEGRAM_BOT_TOKEN is set."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        return {"sent": False, "delivery_status": "SIMULATED_NO_TOKEN", "chat_id": chat_id}

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    body = json.dumps({"chat_id": chat_id, "text": text[:4096]}).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return {
                "sent": bool(data.get("ok")),
                "delivery_status": "SENT" if data.get("ok") else "FAILED",
                "chat_id": chat_id,
                "telegram_message_id": (data.get("result") or {}).get("message_id"),
            }
    except urllib.error.HTTPError as exc:
        error_code = None
        description = "Telegram Bot API rejected the message"
        try:
            data = json.loads(exc.read().decode("utf-8"))
            error_code = data.get("error_code")
            if isinstance(data.get("description"), str):
                description = data["description"]
        except (UnicodeDecodeError, ValueError):
            pass
        # Telegram's error description is useful for diagnosis; never log the request URL,
        # which contains the bot token, or any response payload beyond these safe fields.
        description = description.replace(token, "[REDACTED]").replace("\r", " ").replace("\n", " ")[:200]
        _logger.warning(
            "telegram_send_rejected http_status=%s error_code=%s description=%s",
            exc.code,
            error_code,
            description,
        )
        return {"sent": False, "delivery_status": "DELIVERY_FAILED", "chat_id": chat_id}
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        if isinstance(exc, urllib.error.URLError):
            reason = getattr(exc, "reason", None)
            _logger.warning(
                "telegram_send_failed chat_id=%s error=%s reason_type=%s reason_errno=%s",
                chat_id,
                type(exc).__name__,
                type(reason).__name__,
                getattr(reason, "errno", None),
            )
        else:
            _logger.warning("telegram_send_failed chat_id=%s error=%s", chat_id, type(exc).__name__)
        return {"sent": False, "delivery_status": "DELIVERY_FAILED", "chat_id": chat_id}
