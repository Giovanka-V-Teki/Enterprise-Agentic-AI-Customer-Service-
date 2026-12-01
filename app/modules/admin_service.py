"""Unit 14 — Least-privilege System Administration service (secret-safe, audited).

RBAC-05: Admin operations govern tool registry, role matrix visibility, and
non-secret runtime configuration. They never expose credentials, API keys,
database passwords, or unmasked customer conversation content.
"""
from __future__ import annotations

import os
import time
from typing import Any

from fastapi import HTTPException

from ..core import audit as audit_svc
from ..core.rbac import HUMAN_ROLES, ROLE_PERMS
from . import tool_gateway as tg

_RUNTIME_CONFIG: dict[str, Any] = {
    "default_sla_warning_pct": 80,
    "max_tool_timeout_ms": 15000,
    "email_outbound_enabled": True,
    "maintenance_banner": "",
}


def _db_dialect() -> str:
    raw = os.getenv("DATABASE_URL", "sqlite:///./eaics_local.db")
    if "://" in raw:
        return raw.split("://", 1)[0].split("+", 1)[0]
    return "unknown"


def _secret_safe_integrations() -> dict[str, Any]:
    return {
        "environment": os.getenv("ENVIRONMENT", "development"),
        "database_dialect": _db_dialect(),
        "llm_provider": os.getenv("LLM_PROVIDER", "stub"),
        "llm_model": os.getenv("LLM_MODEL", "stub-1.0"),
        "llm_api_key_configured": bool(os.getenv("LLM_API_KEY", "").strip()),
        "jwt_configured": len(os.getenv("JWT_SIGNING_KEY", "")) >= 32
        and bool(os.getenv("JWT_ISSUER", "").strip())
        and bool(os.getenv("JWT_AUDIENCE", "").strip()),
        "email_smtp_host": os.getenv("EMAIL_SMTP_HOST", "") or "not-configured",
        "email_smtp_port": int(os.getenv("EMAIL_SMTP_PORT", "1025") or 1025),
        "email_from": os.getenv("EMAIL_FROM", "support@eaics.local"),
        "dev_customer_auth_enabled": os.getenv("DEV_CUSTOMER_AUTH_ENABLED", "").lower() == "true",
        "dev_staff_auth_enabled": os.getenv("DEV_STAFF_AUTH_ENABLED", "").lower() == "true",
    }


def list_tools() -> dict[str, Any]:
    now = time.time()
    items = []
    for name, meta in sorted(tg.REGISTRY.items()):
        c = tg._circuits.get(name) or {}
        circuit_open = bool(c.get("open") and float(c.get("until", 0)) > now)
        items.append(
            {
                "name": name,
                "version": meta.get("version", "1.0.0"),
                "risk": meta.get("risk", "READ"),
                "al": meta.get("al", "AL0"),
                "idempotent": bool(meta.get("idempotent", False)),
                "timeout_ms": int(meta.get("timeout_ms", 5000)),
                "approval": bool(meta.get("approval", False)),
                "circuit_open": circuit_open,
            }
        )
    return {
        "tools": items,
        "prohibited": sorted(tg.PROHIBITED),
        "total_registered": len(items),
        "total_prohibited": len(tg.PROHIBITED),
        "open_circuits": sum(1 for item in items if item["circuit_open"]),
    }


def update_tool(
    tool_name: str,
    patch: dict[str, Any],
    *,
    tenant_id: str,
    actor_id: str,
    actor_type: str,
    corr: str,
) -> dict[str, Any]:
    if tool_name in tg.PROHIBITED:
        raise HTTPException(
            status_code=403,
            detail={
                "error_code": "E_PROHIBITED_TOOL",
                "message": f"Tool '{tool_name}' berada di daftar terlarang permanen dan tidak dapat diaktifkan.",
            },
        )
    if tool_name not in tg.REGISTRY:
        raise HTTPException(
            status_code=404,
            detail={"error_code": "E_TOOL_NOT_FOUND", "message": f"Tool '{tool_name}' tidak ditemukan di registry."},
        )

    meta = tg.REGISTRY[tool_name]
    now = time.time()
    prev_circuit = bool((tg._circuits.get(tool_name) or {}).get("open") and float((tg._circuits.get(tool_name) or {}).get("until", 0)) > now)
    before = {
        "timeout_ms": int(meta.get("timeout_ms", 5000)),
        "approval": bool(meta.get("approval", False)),
        "circuit_open": prev_circuit,
    }

    if "timeout_ms" in patch and patch["timeout_ms"] is not None:
        try:
            t_ms = int(patch["timeout_ms"])
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail={"error_code": "E_INVALID_CONFIG", "message": "timeout_ms harus berupa angka."})
        max_allowed = int(_RUNTIME_CONFIG["max_tool_timeout_ms"])
        if t_ms < 500 or t_ms > max_allowed:
            raise HTTPException(
                status_code=400,
                detail={"error_code": "E_INVALID_CONFIG", "message": f"timeout_ms harus di antara 500 dan {max_allowed} ms."},
            )
        meta["timeout_ms"] = t_ms

    if "approval" in patch and patch["approval"] is not None:
        if meta.get("risk") == "WRITE_HIGH" and not bool(patch["approval"]):
            raise HTTPException(
                status_code=400,
                detail={"error_code": "E_POLICY_INVARIANT", "message": "Tool berisiko WRITE_HIGH wajib tetap memerlukan persetujuan (approval)."},
            )
        meta["approval"] = bool(patch["approval"])

    if "circuit_open" in patch and patch["circuit_open"] is not None:
        if bool(patch["circuit_open"]):
            tg._circuits[tool_name] = {"open": True, "until": time.time() + 3600}
        else:
            tg._circuits.pop(tool_name, None)

    after_circuit = bool((tg._circuits.get(tool_name) or {}).get("open") and float((tg._circuits.get(tool_name) or {}).get("until", 0)) > time.time())
    after = {
        "timeout_ms": int(meta.get("timeout_ms", 5000)),
        "approval": bool(meta.get("approval", False)),
        "circuit_open": after_circuit,
    }

    audit_svc.emit(
        tenant_id,
        corr,
        actor_type,
        actor_id,
        "admin.tool.updated",
        "tool",
        tool_name,
        "admin-service",
        reason=str(patch.get("reason") or "registry_update")[:120],
        before=before,
        after=after,
    )
    return {
        "name": tool_name,
        "version": meta.get("version", "1.0.0"),
        "risk": meta.get("risk", "READ"),
        "al": meta.get("al", "AL0"),
        "idempotent": bool(meta.get("idempotent", False)),
        **after,
    }


def list_roles() -> dict[str, Any]:
    roles = []
    for role_name, perms in sorted(ROLE_PERMS.items()):
        sorted_perms = sorted(perms)
        roles.append(
            {
                "role": role_name,
                "is_human": role_name in HUMAN_ROLES,
                "permissions": sorted_perms,
                "permission_count": len(sorted_perms),
                "can_read_conversations": "conversation.read" in perms,
            }
        )
    return {
        "roles": roles,
        "rbac_invariants": [
            "RBAC-05: Role admin tidak memiliki izin conversation.read/write sehingga tidak dapat membaca isi percakapan atau PII nasabah.",
            "RBAC-02: Role management hanya memiliki akses agregat analitik dan tidak dapat memodifikasi kasus/tiket.",
            "DUAL-CUSTODY: Persetujuan aksi sensitif (WRITE_HIGH) wajib diputuskan oleh supervisor manusia yang berbeda dari pemohon.",
        ],
    }


def get_config() -> dict[str, Any]:
    return {
        "runtime": dict(_RUNTIME_CONFIG),
        "integrations": _secret_safe_integrations(),
    }


def update_config(
    patch: dict[str, Any],
    *,
    tenant_id: str,
    actor_id: str,
    actor_type: str,
    corr: str,
) -> dict[str, Any]:
    allowed_keys = set(_RUNTIME_CONFIG.keys())
    unknown = [k for k in patch.keys() if k not in allowed_keys and k != "reason"]
    if unknown:
        raise HTTPException(
            status_code=400,
            detail={"error_code": "E_INVALID_CONFIG", "message": f"Kunci konfigurasi tidak didukung: {', '.join(sorted(unknown))}"},
        )

    before = dict(_RUNTIME_CONFIG)
    if "default_sla_warning_pct" in patch:
        try:
            pct = int(patch["default_sla_warning_pct"])
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail={"error_code": "E_INVALID_CONFIG", "message": "default_sla_warning_pct harus berupa angka."})
        if pct < 50 or pct > 95:
            raise HTTPException(status_code=400, detail={"error_code": "E_INVALID_CONFIG", "message": "default_sla_warning_pct harus antara 50 dan 95."})
        _RUNTIME_CONFIG["default_sla_warning_pct"] = pct

    if "max_tool_timeout_ms" in patch:
        try:
            ms = int(patch["max_tool_timeout_ms"])
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail={"error_code": "E_INVALID_CONFIG", "message": "max_tool_timeout_ms harus berupa angka."})
        if ms < 1000 or ms > 30000:
            raise HTTPException(status_code=400, detail={"error_code": "E_INVALID_CONFIG", "message": "max_tool_timeout_ms harus antara 1000 dan 30000 ms."})
        _RUNTIME_CONFIG["max_tool_timeout_ms"] = ms

    if "email_outbound_enabled" in patch:
        _RUNTIME_CONFIG["email_outbound_enabled"] = bool(patch["email_outbound_enabled"])

    if "maintenance_banner" in patch:
        banner = str(patch["maintenance_banner"] or "").strip()
        if len(banner) > 200:
            raise HTTPException(status_code=400, detail={"error_code": "E_INVALID_CONFIG", "message": "maintenance_banner maksimal 200 karakter."})
        _RUNTIME_CONFIG["maintenance_banner"] = banner

    after = dict(_RUNTIME_CONFIG)
    audit_svc.emit(
        tenant_id,
        corr,
        actor_type,
        actor_id,
        "admin.config.updated",
        "config",
        "runtime",
        "admin-service",
        reason=str(patch.get("reason") or "config_update")[:120],
        before=before,
        after=after,
    )
    return get_config()


def get_overview(tenant_id: str) -> dict[str, Any]:
    tools = list_tools()
    roles = list_roles()
    chain_ok, broken_id = audit_svc.verify_chain(tenant_id)
    return {
        "tenant_id": tenant_id,
        "integrations": _secret_safe_integrations(),
        "runtime": dict(_RUNTIME_CONFIG),
        "tools_summary": {
            "registered": tools["total_registered"],
            "prohibited": tools["total_prohibited"],
            "open_circuits": tools["open_circuits"],
        },
        "roles_summary": {
            "total": len(roles["roles"]),
            "human_roles": sum(1 for r in roles["roles"] if r["is_human"]),
        },
        "audit_chain": {
            "valid": chain_ok,
            "broken_audit_id": broken_id,
        },
    }
