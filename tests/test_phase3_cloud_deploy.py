"""Phase 3 tests: Cloud Postgres URL normalization, safe demo online auth guard, and Vercel proxy contract."""
from __future__ import annotations

import pathlib
import pytest

from app.core.db import normalize_database_url
from app.core.dev_auth import dev_auth_client_allowed, validate_dev_customer_auth_config
from app.core.startup import should_auto_create_schema, validate_runtime_settings


def test_normalize_database_url_for_render_and_railway():
    assert normalize_database_url("postgres://u:p@host:5432/eaics") == "postgresql+psycopg://u:p@host:5432/eaics"
    assert normalize_database_url("postgresql://u:p@host:5432/eaics") == "postgresql+psycopg://u:p@host:5432/eaics"
    assert normalize_database_url("postgresql+psycopg://u:p@host:5432/eaics") == "postgresql+psycopg://u:p@host:5432/eaics"
    assert normalize_database_url("sqlite:///./test.db") == "sqlite:///./test.db"


def test_demo_environment_allows_fixed_account_auth_while_production_fails_closed():
    # Allowed in demo and development
    validate_dev_customer_auth_config(environment="demo", enabled="true", staff_enabled="true")
    validate_dev_customer_auth_config(environment="development", enabled="true", staff_enabled="true")

    # Production and staging remain strictly fail-closed
    with pytest.raises(RuntimeError):
        validate_dev_customer_auth_config(environment="production", enabled="true", staff_enabled="false")
    with pytest.raises(RuntimeError):
        validate_dev_customer_auth_config(environment="staging", enabled="false", staff_enabled="true")

    ok = validate_runtime_settings({
        "ENVIRONMENT": "demo",
        "JWT_SIGNING_KEY": "a" * 32,
        "JWT_ISSUER": "eaics-demo",
        "JWT_AUDIENCE": "eaics-api",
        "DEV_CUSTOMER_AUTH_ENABLED": "true",
        "DEV_STAFF_AUTH_ENABLED": "true",
        "LLM_PROVIDER": "stub",
    })
    assert ok["valid"] is True

    bad_prod = validate_runtime_settings({
        "ENVIRONMENT": "production",
        "JWT_SIGNING_KEY": "a" * 32,
        "JWT_ISSUER": "eaics-prod",
        "JWT_AUDIENCE": "eaics-api",
        "DEV_CUSTOMER_AUTH_ENABLED": "true",
        "LLM_PROVIDER": "stub",
    })
    assert bad_prod["valid"] is False
    assert should_auto_create_schema(environment="demo", auto_create_flag="", database_url="postgresql+psycopg://x") is True
    assert should_auto_create_schema(environment="production", auto_create_flag="", database_url="postgresql+psycopg://x") is False


def test_dev_auth_client_allowed_demo_vs_development(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("DEMO_ALLOW_PUBLIC_LOGIN", "true")
    assert dev_auth_client_allowed("127.0.0.1") is True
    assert dev_auth_client_allowed("203.0.113.10") is False

    monkeypatch.setenv("ENVIRONMENT", "demo")
    monkeypatch.setenv("DEMO_ALLOW_PUBLIC_LOGIN", "false")
    assert dev_auth_client_allowed("203.0.113.10") is False

    monkeypatch.setenv("DEMO_ALLOW_PUBLIC_LOGIN", "true")
    assert dev_auth_client_allowed("203.0.113.10") is True


def test_vercel_proxy_preserves_bearer_jwt_and_supports_multipart():
    proxy_src = pathlib.Path("web-workspace/api/proxy.js").read_text(encoding="utf-8")
    assert "readRawBody" in proxy_src
    assert "for await (const chunk of req)" in proxy_src
    assert "bodyParser" not in proxy_src
    assert "'x-guest-session'" in proxy_src
    assert "'idempotency-key'" in proxy_src
    assert "if (apiBasicAuth && !headers.has('authorization'))" in proxy_src
    assert "'x-role'" not in proxy_src
