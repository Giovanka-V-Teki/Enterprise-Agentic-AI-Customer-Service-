"""Unit 16 — Startup lifecycle, migration chain, settings validation, and readiness tests."""
from __future__ import annotations

import importlib.util
import pathlib

from fastapi.testclient import TestClient

from app.core.startup import (
    check_readiness,
    redact_log_fields,
    should_auto_create_schema,
    validate_runtime_settings,
)
from app.main import app

client = TestClient(app)


def test_alembic_single_head_migration_chain():
    versions_dir = pathlib.Path("alembic/versions")
    revisions: dict[str, str | None] = {}
    for py_file in sorted(versions_dir.glob("*.py")):
        spec = importlib.util.spec_from_file_location(py_file.stem, py_file)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        revisions[mod.revision] = mod.down_revision

    # Single root (None) and single head (0006)
    roots = [rev for rev, down in revisions.items() if down is None]
    assert len(roots) == 1
    referenced = {down for down in revisions.values() if down is not None}
    heads = [rev for rev in revisions if rev not in referenced]
    assert heads == ["0006"]


def test_auto_create_schema_guard_blocks_production_silent_mutation():
    assert should_auto_create_schema(environment="production", auto_create_flag="", database_url="postgresql://x") is False
    assert should_auto_create_schema(environment="staging", auto_create_flag="", database_url="postgresql://x") is False
    assert should_auto_create_schema(environment="development", auto_create_flag="", database_url="postgresql://x") is True
    assert should_auto_create_schema(environment="production", auto_create_flag="true", database_url="postgresql://x") is True
    assert should_auto_create_schema(environment="development", auto_create_flag="false", database_url="sqlite:///a.db") is False


def test_validate_runtime_settings_and_secret_redaction():
    bad = validate_runtime_settings(
        {
            "ENVIRONMENT": "production",
            "JWT_SIGNING_KEY": "too-short",
            "JWT_ISSUER": "",
            "JWT_AUDIENCE": "",
            "DEV_STAFF_AUTH_ENABLED": "true",
            "LLM_PROVIDER": "unknown_llm",
        }
    )
    assert bad["valid"] is False
    assert len(bad["errors"]) >= 4

    good = validate_runtime_settings(
        {
            "ENVIRONMENT": "production",
            "JWT_SIGNING_KEY": "a" * 40,
            "JWT_ISSUER": "eaics-issuer",
            "JWT_AUDIENCE": "eaics-api",
            "LLM_PROVIDER": "stub",
        }
    )
    assert good["valid"] is True
    assert good["errors"] == []

    redacted = redact_log_fields(
        {
            "correlation_id": "COR-123",
            "authorization": "Bearer super-secret",
            "nested": {"llm_api_key": "AIza-secret", "password": "pw", "safe": "ok"},
        }
    )
    assert redacted["correlation_id"] == "COR-123"
    assert redacted["authorization"] == "[REDACTED]"
    assert redacted["nested"]["llm_api_key"] == "[REDACTED]"
    assert redacted["nested"]["password"] == "[REDACTED]"
    assert redacted["nested"]["safe"] == "ok"


def test_healthz_and_truthful_readyz_200_and_503():
    r_h = client.get("/healthz")
    assert r_h.status_code == 200
    assert r_h.json()["status"] == "ok"
    assert r_h.json()["correlation_id"]

    r_r = client.get("/readyz")
    assert r_r.status_code == 200
    body = r_r.json()
    assert body["status"] == "ready"
    assert body["db"] == "up"
    assert body["checks"]["database"] == "ok"

    # Simulate broken DB engine -> readiness must report False / db down
    class _BrokenEngine:
        def connect(self):
            raise RuntimeError("db offline")

    ready, payload = check_readiness(_BrokenEngine())
    assert ready is False
    assert payload["status"] == "not_ready"
    assert payload["db"] == "down"
    assert payload["checks"]["database"] == "failed"
