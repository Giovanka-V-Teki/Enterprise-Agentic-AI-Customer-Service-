"""Unit 16 — Startup lifecycle guard, settings validation, secret-safe logging, and readiness."""
from __future__ import annotations

import os
from typing import Any, Mapping

from sqlalchemy import text

SENSITIVE_KEY_TOKENS = (
    "password",
    "secret",
    "token",
    "api_key",
    "apikey",
    "authorization",
    "signing_key",
    "private_key",
)


def should_auto_create_schema(
    environment: str | None = None,
    auto_create_flag: str | None = None,
    database_url: str | None = None,
) -> bool:
    """Prevent silent schema mutation in staging/production unless explicitly opted in."""
    flag = (auto_create_flag if auto_create_flag is not None else os.getenv("AUTO_CREATE_SCHEMA", "")).strip().lower()
    if flag in ("true", "1", "yes"):
        return True
    if flag in ("false", "0", "no"):
        return False
    env = (environment if environment is not None else os.getenv("ENVIRONMENT", "development")).strip().lower()
    db_url = (database_url if database_url is not None else os.getenv("DATABASE_URL", "")).strip().lower()
    if env in ("production", "staging", "prod"):
        return False
    return env in ("development", "demo") or db_url.startswith("sqlite")


def validate_runtime_settings(env_map: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Validate critical runtime settings without exposing secret values."""
    src = env_map if env_map is not None else os.environ
    errors: list[str] = []
    warnings: list[str] = []

    env = (src.get("ENVIRONMENT") or "development").strip().lower()
    jwt_key = src.get("JWT_SIGNING_KEY") or ""
    jwt_iss = (src.get("JWT_ISSUER") or "").strip()
    jwt_aud = (src.get("JWT_AUDIENCE") or "").strip()

    if len(jwt_key) < 32:
        errors.append("JWT_SIGNING_KEY must be at least 32 characters")
    if not jwt_iss:
        errors.append("JWT_ISSUER is required")
    if not jwt_aud:
        errors.append("JWT_AUDIENCE is required")

    dev_cust = (src.get("DEV_CUSTOMER_AUTH_ENABLED") or "").strip().lower() == "true"
    dev_staff = (src.get("DEV_STAFF_AUTH_ENABLED") or "").strip().lower() == "true"
    if (dev_cust or dev_staff) and env not in ("development", "demo"):
        errors.append("DEV_*_AUTH_ENABLED is forbidden outside ENVIRONMENT=development or demo")

    llm_provider = (src.get("LLM_PROVIDER") or "stub").strip().lower()
    if llm_provider not in {"stub", "gemini"}:
        errors.append(f"Unsupported LLM_PROVIDER: {llm_provider}")
    elif llm_provider == "gemini" and not (src.get("LLM_API_KEY") or "").strip():
        warnings.append("LLM_PROVIDER=gemini without LLM_API_KEY; will fall back to safe responses")

    return {
        "valid": len(errors) == 0,
        "environment": env,
        "errors": errors,
        "warnings": warnings,
    }


def redact_log_fields(payload: Any) -> Any:
    """Recursively redact sensitive keys so operational logs never leak secrets."""
    if isinstance(payload, dict):
        out = {}
        for k, v in payload.items():
            low = str(k).lower()
            if any(tok in low for tok in SENSITIVE_KEY_TOKENS):
                out[k] = "[REDACTED]"
            else:
                out[k] = redact_log_fields(v)
        return out
    if isinstance(payload, list):
        return [redact_log_fields(item) for item in payload]
    return payload


def check_readiness(db_engine, env_map: Mapping[str, str] | None = None) -> tuple[bool, dict[str, Any]]:
    """Run live DB connectivity probe and settings validation for /readyz."""
    src = env_map if env_map is not None else os.environ
    db_ok = True
    db_error: str | None = None
    try:
        with db_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:  # noqa: BLE001
        db_ok = False
        db_error = type(exc).__name__

    settings = validate_runtime_settings(src)
    ready = db_ok and settings["valid"]
    payload = {
        "status": "ready" if ready else "not_ready",
        "api": "up",
        "db": "up" if db_ok else "down",
        "db_error": db_error,
        "sla_engine": "up",
        "outbox": "available" if db_ok else "unavailable",
        "checks": {
            "database": "ok" if db_ok else "failed",
            "settings": "ok" if settings["valid"] else "failed",
            "llm_provider": (src.get("LLM_PROVIDER") or "stub").strip().lower(),
            "smtp_configured": bool((src.get("EMAIL_SMTP_HOST") or "").strip()),
        },
        "settings_errors": settings["errors"],
    }
    return ready, payload
