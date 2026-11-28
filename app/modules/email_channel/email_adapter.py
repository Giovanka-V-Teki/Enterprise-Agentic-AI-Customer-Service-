from __future__ import annotations

import base64
import binascii
import os
import smtplib
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import parseaddr

from .schemas import EmailInboundRequest


def parse_rfc822(raw: bytes) -> EmailInboundRequest:
    """Normalize an RFC822 message to the same validated webhook envelope."""
    message = BytesParser(policy=policy.default).parsebytes(raw)
    sender = parseaddr(message.get("From", ""))[1]
    bodies: list[str] = []
    attachments = []
    for part in message.walk():
        if part.is_multipart():
            continue
        payload = part.get_payload(decode=True) or b""
        filename = part.get_filename()
        if filename:
            attachments.append({"filename": filename, "content_type": part.get_content_type(),
                                "size_bytes": len(payload), "content_base64": base64.b64encode(payload).decode("ascii")})
        elif part.get_content_type() == "text/plain":
            charset = part.get_content_charset() or "utf-8"
            bodies.append(payload.decode(charset, errors="replace"))
    return EmailInboundRequest.model_validate({
        "from": sender, "subject": str(message.get("Subject", "(no subject)")),
        "body": "\n".join(bodies).strip(), "provider_message_id": message.get("Message-ID"),
        "attachments": attachments,
    })


def validate_attachments(attachments: list[dict]) -> list[dict]:
    safe = []
    total = 0
    allowed = {
        ".pdf": ("application/pdf",),
        ".png": ("image/png",),
        ".jpg": ("image/jpeg",), ".jpeg": ("image/jpeg",),
        ".txt": ("text/plain",),
        ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document",),
    }
    for attachment in attachments:
        name = attachment["filename"].strip()
        extension = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
        content_type = attachment["content_type"].lower().split(";", 1)[0].strip()
        if not name or extension not in allowed or content_type not in allowed[extension]:
            raise ValueError("unsupported email attachment")
        raw = attachment.get("content_base64")
        if raw:
            try:
                data = base64.b64decode(raw, validate=True)
            except (ValueError, binascii.Error) as exc:
                raise ValueError("invalid attachment encoding") from exc
            if len(data) != attachment["size_bytes"]:
                raise ValueError("attachment size does not match content")
            signatures = {".pdf": data.startswith(b"%PDF-"), ".png": data.startswith(b"\x89PNG\r\n\x1a\n"),
                          ".jpg": data.startswith(b"\xff\xd8\xff"), ".jpeg": data.startswith(b"\xff\xd8\xff"),
                          ".docx": data.startswith(b"PK\x03\x04"), ".txt": True}
            if not signatures[extension]:
                raise ValueError("attachment content does not match its declared format")
            if extension == ".txt":
                try:
                    decoded = data.decode("utf-8")
                except UnicodeDecodeError as exc:
                    raise ValueError("text attachment is not valid UTF-8") from exc
                if any(ord(char) < 9 or 13 < ord(char) < 32 for char in decoded):
                    raise ValueError("text attachment contains control characters")
        elif attachment["size_bytes"] > 0:
            raise ValueError("attachment content is required for validation")
        total += attachment["size_bytes"]
        if total > 10 * 1024 * 1024:
            raise ValueError("combined attachments exceed 10 MB")
        # File bytes are intentionally discarded until quarantine/scanning storage is configured.
        safe.append({"filename": name, "content_type": attachment["content_type"],
                     "size_bytes": attachment["size_bytes"]})
    return safe


def send_email(to: str, subject: str, body: str) -> None:
    message = EmailMessage()
    message["From"] = os.getenv("EMAIL_FROM", "support@eaics.local")
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    host = os.getenv("EMAIL_SMTP_HOST", "localhost")
    port = int(os.getenv("EMAIL_SMTP_PORT", "1025"))
    timeout = float(os.getenv("EMAIL_SMTP_TIMEOUT", "8"))
    with smtplib.SMTP(host, port, timeout=timeout) as client:
        client.send_message(message)


def conversation_subject(subject: str, conversation_id: str) -> str:
    import re
    cleaned = re.sub(r"\s*\[CONV-[^\]]+\]", "", subject, flags=re.IGNORECASE).strip()
    return f"[CONV-{conversation_id}] {(cleaned or 'Customer service')[:950]}"
