"""Routes Kelompok A [CONV/AUTH/INT/KM/ORC/TOOL/SVC] — FRD §6.2-6.8, TRD §4.1-4.10, §7.
Diregistrasi dari app.main agar B tetap utuh (satu kesatuan project, ADR-01)."""
from __future__ import annotations
import base64
import hashlib
import hmac
import json
import logging
import os
import re
from datetime import datetime
from fastapi import Depends, Request, UploadFile, File, Form
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import or_, and_, func
from ..core.rbac import require_human_perm, require_perm, optional_principal, _forbidden
from ..core.guest_session import guest_tenant_id, issue_guest_session, verify_guest_session
from ..core.errors import AppError
from ..core.db import SessionLocal, safe_database_identity
from ..core import audit as audit_svc

_logger = logging.getLogger("eaics.knowledge")
_logger.setLevel(logging.INFO)

def _log_knowledge_diagnostic(db, tenant_id: str, event: str, outcome: str = "ok") -> None:
    """Operational counters only: no credentials, customer text, or file contents."""
    from ..modules.models_a import KnowledgeDocumentRow
    try:
        rows = (db.query(KnowledgeDocumentRow.status, func.count(KnowledgeDocumentRow.document_id))
                .filter(KnowledgeDocumentRow.tenant_id == tenant_id)
                .group_by(KnowledgeDocumentRow.status).all())
    except Exception as exc:
        _logger.warning("knowledge_diag event=%s environment=%s database=%s tenant_id=%s outcome=count_error error_type=%s",
                        event, os.getenv("ENVIRONMENT", "unset"), safe_database_identity(),
                        tenant_id, type(exc).__name__)
        return
    counts = {str(status): int(count) for status, count in rows}
    _logger.warning("knowledge_diag event=%s environment=%s database=%s tenant_id=%s documents=%d statuses=%s outcome=%s",
                 event, os.getenv("ENVIRONMENT", "unset"), safe_database_identity(), tenant_id,
                 sum(counts.values()), json.dumps(counts, sort_keys=True, separators=(",", ":")), outcome)

def register(app):
    from ..core.rbac import rotate_refresh_token, HUMAN_ROLES
    from ..core.dev_auth import validate_dev_customer_auth_config, issue_dev_access_token, dev_auth_client_allowed
    from ..modules import conversation as ConvSvc
    from ..modules import auth as AuthSvc
    from ..modules import intent as IntentSvc
    from ..modules import knowledge as KmSvc
    from ..modules import orchestrator as Orc
    from ..modules import tool_gateway as Gw
    from ..modules import corebank as Sim
    from ..modules import workflows as Wf
    from ..modules.models_a import ConversationRow, ChannelSessionRow, MessageRow, IntentRow, CustomerRequestRow
    from ..modules import models as BModels
    from ..modules.models_a import KnowledgeArticleRow, KnowledgeDocumentRow

    class DevLoginIn(BaseModel):
        username: str = Field(min_length=1, max_length=100)
        password: str = Field(min_length=1, max_length=256)

    class CustomerChatIn(BaseModel):
        text: str = Field(min_length=1, max_length=4000)
        conversation_id: str | None = Field(default=None, min_length=1, max_length=30)
        channel: str = "WEB_CHAT"
        force_new: bool = False

    def dev_auth_enabled():
        enabled = os.getenv("DEV_CUSTOMER_AUTH_ENABLED", "").lower() == "true"
        env = os.getenv("ENVIRONMENT", "")
        validate_dev_customer_auth_config(env, "true" if enabled else "false")
        return enabled and env.lower() in ("development", "demo")

    @app.post("/v1/dev-auth/customer/login")
    async def dev_customer_login(body: dict, request: Request):
        if not dev_auth_enabled() or not dev_auth_client_allowed(request.client.host if request.client else None):
            raise AppError("E_UNAVAILABLE", "local customer sign-in is not enabled", customer_message_id="AUTH.DEV_UNAVAILABLE")
        try:
            credentials = DevLoginIn.model_validate(body) if hasattr(DevLoginIn, "model_validate") else DevLoginIn.parse_obj(body)
        except ValidationError as exc:
            raise AppError("E_VALIDATION", "username and password are required", customer_message_id="AUTH.LOGIN_INVALID") from exc
        try:
            accounts = json.loads(os.getenv("DEV_CUSTOMER_ACCOUNTS", "{}"))
        except (ValueError, TypeError):
            accounts = None
        if not isinstance(accounts, dict) or len(accounts) > 50:
            raise AppError("E_UNAVAILABLE", "local customer sign-in is not configured", customer_message_id="AUTH.DEV_UNAVAILABLE")
        account = accounts.get(credentials.username)
        if account is None:
            # Preserve the original one-account development configuration for existing setups.
            account = {"password": os.getenv("DEV_CUSTOMER_PASSWORD", ""),
                       "actor_id": os.getenv("DEV_CUSTOMER_ID", ""),
                       "tenant_id": os.getenv("DEV_TENANT_ID", "")}
            configured_username = os.getenv("DEV_CUSTOMER_USERNAME", "")
            if credentials.username != configured_username:
                account = None
        if not isinstance(account, dict):
            raise AppError("E_UNAUTHORISED", "invalid sign-in credentials", customer_message_id="AUTH.INVALID_CREDENTIALS")
        password, actor, tenant = (account.get("password"), account.get("actor_id"),
                                   account.get("tenant_id"))
        key = os.getenv("JWT_SIGNING_KEY", "")
        if (not isinstance(password, str) or len(password) < 20 or len(key) < 32 or
                not isinstance(actor, str) or not actor or not isinstance(tenant, str) or not tenant or
                len(actor) > 30 or len(tenant) > 30):
            raise AppError("E_UNAVAILABLE", "local customer sign-in is not configured", customer_message_id="AUTH.DEV_UNAVAILABLE")
        if not hmac.compare_digest(credentials.password.encode(), password.encode()):
            raise AppError("E_UNAUTHORISED", "invalid sign-in credentials", customer_message_id="AUTH.INVALID_CREDENTIALS")
        try:
            token, lifetime = issue_dev_access_token(actor, tenant, "customer")
        except ValueError as exc:
            raise AppError("E_UNAVAILABLE", "local customer sign-in is not configured", customer_message_id="AUTH.DEV_UNAVAILABLE") from exc
        return {"access_token": token, "token_type": "Bearer", "expires_in": lifetime,
                "principal": {"actor_id": actor, "role": "customer", "tenant_id": tenant}}

    @app.post("/v1/dev-auth/staff/login")
    async def dev_staff_login(body: dict, request: Request):
        enabled = os.getenv("DEV_STAFF_AUTH_ENABLED", "").lower() == "true"
        env = os.getenv("ENVIRONMENT", "")
        validate_dev_customer_auth_config(env, staff_enabled="true" if enabled else "false")
        if not enabled or env.lower() not in ("development", "demo") or not dev_auth_client_allowed(request.client.host if request.client else None):
            raise AppError("E_UNAVAILABLE", "local staff sign-in is not enabled", customer_message_id="AUTH.DEV_UNAVAILABLE")
        try:
            credentials = DevLoginIn.model_validate(body) if hasattr(DevLoginIn, "model_validate") else DevLoginIn.parse_obj(body)
        except ValidationError as exc:
            raise AppError("E_VALIDATION", "username and password are required", customer_message_id="AUTH.LOGIN_INVALID") from exc
        try:
            accounts = json.loads(os.getenv("DEV_STAFF_ACCOUNTS", "{}"))
        except (ValueError, TypeError):
            accounts = None
        if not isinstance(accounts, dict) or len(accounts) > 50:
            raise AppError("E_UNAVAILABLE", "local staff sign-in is not configured", customer_message_id="AUTH.DEV_UNAVAILABLE")
        account = accounts.get(credentials.username)
        if not isinstance(account, dict):
            raise AppError("E_UNAUTHORISED", "invalid sign-in credentials", customer_message_id="AUTH.INVALID_CREDENTIALS")
        actor, tenant, role, password = (account.get("actor_id"), account.get("tenant_id"),
                                         account.get("role"), account.get("password"))
        staff_roles = HUMAN_ROLES - {"customer"}
        if (not isinstance(actor, str) or not 1 <= len(actor) <= 60 or
                not isinstance(tenant, str) or not 1 <= len(tenant) <= 30 or
                not isinstance(role, str) or role not in staff_roles or
                not isinstance(password, str) or len(password) < 20):
            raise AppError("E_UNAVAILABLE", "local staff sign-in configuration is invalid", customer_message_id="AUTH.DEV_UNAVAILABLE")
        if not hmac.compare_digest(credentials.password.encode(), password.encode()):
            raise AppError("E_UNAUTHORISED", "invalid sign-in credentials", customer_message_id="AUTH.INVALID_CREDENTIALS")
        try:
            token, lifetime = issue_dev_access_token(actor, tenant, role)
        except ValueError as exc:
            raise AppError("E_UNAVAILABLE", "local staff sign-in is not configured", customer_message_id="AUTH.DEV_UNAVAILABLE") from exc
        _logger.warning("staff_login_succeeded role=%s tenant_id=%s environment=%s database=%s",
                     role, tenant, env.lower(), safe_database_identity())
        return {"access_token": token, "token_type": "Bearer", "expires_in": lifetime,
                "principal": {"actor_id": actor, "role": role, "tenant_id": tenant}}

    def authorized_session(db, session_id: str, ctx):
        session = db.query(ChannelSessionRow).filter_by(channel_session_id=session_id).first()
        if not session:
            return None
        conversation = db.query(ConversationRow).filter_by(
            conversation_id=session.conversation_id, tenant_id=ctx["tenant_id"]).first()
        if not conversation or (ctx["role"] == "customer" and conversation.customer_id != ctx["actor_id"]):
            return None
        return session

    @app.post("/v1/auth/refresh")
    async def auth_refresh(request: Request):
        authorization = request.headers.get("Authorization", "")
        if not authorization.startswith("Bearer "):
            from ..core.rbac import _unauthenticated
            raise _unauthenticated()
        return rotate_refresh_token(authorization[7:].strip())

    # ---- CONV: inbound kanal (FR-CONV-001/004) ----
    @app.post("/v1/channels/{channel}/inbound")
    async def channel_inbound(channel: str, body: dict, request: Request,
                              ctx=Depends(require_perm("conversation.write"))):
        db = SessionLocal()
        try:
            if ctx["role"] == "customer":
                raise AppError("E_PROHIBITED", "customers must use the authenticated chat endpoint", customer_message_id="CONV.CHANNEL_ADAPTER_ONLY")
            ch = channel.upper()
            if ch not in ("WEB_CHAT", "EMAIL", "CONTACT_FORM", "WHATSAPP_SIM", "TELEGRAM"):
                raise AppError("E_VALIDATION", "unknown channel", customer_message_id="CONV.CHANNEL_INVALID")
            # validasi lampiran: tolak exe/oversize (FR-CONV-004 AC1)
            for att in body.get("attachments", []):
                mime = (att.get("mime") or "").lower(); size = att.get("size_bytes", 0)
                if mime in ("application/x-msdownload", "application/x-executable") or att.get("filename", "").endswith(".exe") or size > 10*1024*1024:
                    audit_svc.emit("TNT-TEST", request.state.correlation_id, ctx["actor_type"], ctx["actor_id"],
                                   "attachment.rejected", "attachment", att.get("filename", "?"),
                                   "conversation-svc", conversation_id=None)
                    raise AppError("E_VALIDATION", "attachment rejected: format/ukuran tidak diizinkan. Terima: png/jpg/pdf <10MB",
                                   customer_message_id="CONV.ATTACHMENT_REJECTED")
            actor_handle = ctx["actor_id"] if ctx["role"] == "customer" else body.get("from_handle", "anon")
            return ConvSvc.ingest(db, ch, actor_handle, body.get("text", ""),
                                  body.get("provider_message_id"), body.get("subject"),
                                  ctx, request.state.correlation_id,
                                  tenant=ctx["tenant_id"],
                                  claimed_customer_id=(ctx["actor_id"] if ctx["role"] == "customer" else body.get("claimed_customer_id")))
        finally:
            db.close()

    @app.get("/v1/channels/telegram/status")
    async def telegram_status():
        from . import telegram_channel as TgSvc
        return {"channel": "TELEGRAM", "bot_configured": TgSvc.is_configured()}

    @app.post("/v1/channels/telegram/webhook")
    async def telegram_webhook(body: dict, request: Request):
        from . import telegram_channel as TgSvc
        secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token")
        if not TgSvc.verify_webhook_secret(secret):
            raise AppError("E_UNAUTHORISED", "invalid telegram webhook secret", customer_message_id="AUTH.INVALID_TOKEN")
        parsed = TgSvc.parse_update(body or {})
        if parsed is None:
            return {"ok": True, "ignored": True}
        tenant_id = os.getenv("PUBLIC_CHAT_TENANT_ID", os.getenv("DEV_TENANT_ID", "TNT-TEST")).strip() or "TNT-TEST"
        tg_ctx = {"actor_type": "SYSTEM", "actor_id": "telegram-webhook", "role": "system", "tenant_id": tenant_id}
        db = SessionLocal()
        try:
            ingested = ConvSvc.ingest(
                db, "TELEGRAM", parsed["from_handle"], parsed["text"],
                parsed["provider_message_id"], None, tg_ctx, request.state.correlation_id,
                tenant=tenant_id,
            )
            if ingested.get("replayed"):
                return {"ok": True, "replayed": True, "conversation_id": ingested["conversation_id"]}
            conv_id = ingested["conversation_id"]
            turn = Orc.run_turn(
                db, conv_id, parsed["text"], request.state.correlation_id,
                channel="TELEGRAM", tenant_id=tenant_id, authenticated=False,
            )
            delivery = TgSvc.send_message(parsed["chat_id"], turn.get("reply", ""))
            return {
                "ok": True,
                "channel": "TELEGRAM",
                "conversation_id": conv_id,
                "turn": turn,
                "delivery": delivery,
            }
        finally:
            db.close()

    # ---- Chat turn orkestrasi (FR-ORC) ----
    def _owned_customer_conversation(db, conversation_id: str, ctx):
        conversation = db.query(ConversationRow).filter_by(
            conversation_id=conversation_id, tenant_id=ctx["tenant_id"]).first()
        if not conversation or (ctx["role"] == "customer" and conversation.customer_id != ctx["actor_id"]):
            raise AppError("E_NOT_FOUND", "conversation not found", customer_message_id="CONV.NOT_FOUND")
        return conversation

    def _claim_guest_conversation(db, conversation, ctx, guest_token: str, corr: str) -> bool:
        """Attach a Tier-1 guest conversation to the signed-in customer.

        The guest token proves ownership of the anonymous conversation, so a
        guessed conversation ID alone can never transfer history to an account.
        """
        if conversation.tenant_id != ctx["tenant_id"]:
            return False
        if conversation.customer_id not in (None, "guest_customer"):
            return False
        if not verify_guest_session(guest_token, conversation.conversation_id, ctx["tenant_id"]):
            return False
        conversation.customer_id = ctx["actor_id"]
        conversation.claimed_customer_id = ctx["actor_id"]
        sess = (db.query(ChannelSessionRow)
                .filter_by(conversation_id=conversation.conversation_id, channel="WEB_CHAT")
                .order_by(ChannelSessionRow.started_at.desc()).first())
        if sess:
            from datetime import timedelta, timezone as _tz
            now = datetime.now(_tz.utc)
            sess.assurance_level = "AL1"
            sess.al_method = ["SESSION_LOGIN"]
            sess.al_established_at = now
            sess.al_expires_at = now + timedelta(seconds=AuthSvc.TTL["AL1"])
        db.commit()
        audit_svc.emit(ctx["tenant_id"], corr, "CUSTOMER", ctx["actor_id"],
                       "auth.guest_session_claimed", "conversation",
                       conversation.conversation_id, "identity-svc",
                       conversation_id=conversation.conversation_id)
        return True

    def _otp_simulation_enabled() -> bool:
        if os.getenv("TEST_MODE", "false").lower() in ("1", "true", "yes"):
            return True
        if os.getenv("ENVIRONMENT", "").lower() not in ("development", "demo"):
            return False
        return os.getenv("OTP_SIMULATOR_ENABLED", "true").lower() in ("1", "true", "yes")

    @app.post("/v1/chat/messages")
    async def chat_message(body: dict, request: Request, ctx=Depends(optional_principal)):
        db = SessionLocal()
        try:
            is_guest = ctx is None
            if is_guest:
                ctx = {
                    "actor_id": "guest_customer",
                    "actor_type": "CUSTOMER",
                    "identity_type": "guest",
                    "role": "customer",
                    "tenant_id": guest_tenant_id(),
                    "permissions": {"conversation.read", "conversation.write"},
                    "scope": [],
                    "jti": "",
                    "token_use": "guest",
                    "assurance_level": "AL0",
                }
            authenticated = bool(not is_guest and ctx.get("role") == "customer")
            guest_token = request.headers.get("X-Guest-Session", "").strip()
            if ctx["role"] == "customer":
                try:
                    parsed = CustomerChatIn.model_validate(body) if hasattr(CustomerChatIn, "model_validate") else CustomerChatIn.parse_obj(body)
                except ValidationError as exc:
                    raise AppError("E_VALIDATION", "message must contain 1 to 4000 characters", customer_message_id="CONV.MESSAGE_INVALID") from exc
                if not parsed.text.strip():
                    raise AppError("E_VALIDATION", "message must contain non-whitespace text", customer_message_id="CONV.MESSAGE_INVALID")
                if parsed.channel != "WEB_CHAT":
                    raise AppError("E_VALIDATION", "customer web chat only supports WEB_CHAT", customer_message_id="CONV.CHANNEL_INVALID")
                if parsed.conversation_id:
                    if is_guest:
                        # Public chats are protected by a signed session bound to the
                        # conversation, not by possession of a short identifier.
                        if not verify_guest_session(guest_token, parsed.conversation_id, ctx["tenant_id"]):
                            raise AppError("E_UNAUTHORISED", "guest session required",
                                           customer_message_id="CONV.GUEST_SESSION_REQUIRED")
                        guest_conv = db.query(ConversationRow).filter_by(
                            conversation_id=parsed.conversation_id, tenant_id=ctx["tenant_id"]).first()
                        if not guest_conv or guest_conv.customer_id not in (None, "guest_customer"):
                            raise AppError("E_NOT_FOUND", "conversation not found", customer_message_id="CONV.NOT_FOUND")
                    else:
                        owned = db.query(ConversationRow).filter_by(
                            conversation_id=parsed.conversation_id, tenant_id=ctx["tenant_id"]).first()
                        if not owned:
                            raise AppError("E_NOT_FOUND", "conversation not found", customer_message_id="CONV.NOT_FOUND")
                        if owned.customer_id != ctx["actor_id"]:
                            # Allow a signed-in customer to continue their own public
                            # chat, but only with the guest proof issued at Tier 1.
                            if not _claim_guest_conversation(db, owned, ctx, guest_token,
                                                             request.state.correlation_id):
                                raise AppError("E_NOT_FOUND", "conversation not found", customer_message_id="CONV.NOT_FOUND")
                key_header = request.headers.get("Idempotency-Key", "")
                if is_guest and not key_header:
                    import uuid
                    key_header = f"guest-{uuid.uuid4().hex}"
                elif not re.fullmatch(r"[A-Za-z0-9._~-]{16,128}", key_header):
                    raise AppError("E_VALIDATION", "a valid Idempotency-Key is required", customer_message_id="CONV.IDEMPOTENCY_KEY_REQUIRED")
                request_id = hashlib.sha256(f'{ctx["tenant_id"]}\0{ctx["actor_id"]}\0{key_header}'.encode()).hexdigest()
                fingerprint = hashlib.sha256(json.dumps(parsed.model_dump() if hasattr(parsed, "model_dump") else parsed.dict(), sort_keys=True, separators=(",", ":")).encode()).hexdigest()
                prior = db.query(CustomerRequestRow).filter_by(request_id=request_id).first()
                if prior:
                    if prior.request_hash != fingerprint:
                        raise AppError("E_CONFLICT", "idempotency key was used with different content", customer_message_id="CONV.IDEMPOTENCY_CONFLICT")
                    if prior.state != "COMPLETE" or prior.response is None:
                        raise AppError("E_CONFLICT", "request is already being processed or did not complete", customer_message_id="CONV.REQUEST_IN_PROGRESS")
                    return prior.response
                ledger = CustomerRequestRow(request_id=request_id, tenant_id=ctx["tenant_id"], actor_id=ctx["actor_id"], request_hash=fingerprint, state="PROCESSING")
                db.add(ledger)
                try:
                    db.commit()
                except Exception:
                    db.rollback()
                    prior = db.query(CustomerRequestRow).filter_by(request_id=request_id).first()
                    if prior and prior.request_hash == fingerprint and prior.state == "COMPLETE": return prior.response
                    raise AppError("E_CONFLICT", "request is already being processed", customer_message_id="CONV.REQUEST_IN_PROGRESS")
                body = {"text": parsed.text, "channel": parsed.channel, "conversation_id": parsed.conversation_id, "force_new": parsed.force_new}
            conv_id = body.get("conversation_id")
            actor_handle = ("anon" if is_guest else ctx["actor_id"]) if ctx["role"] == "customer" else body.get("from_handle", "anon")
            claimed_id = None if is_guest else (ctx["actor_id"] if ctx["role"] == "customer" else body.get("claimed_customer_id"))
            if not conv_id:
                # auto-ingest bila belum ada percakapan
                r = ConvSvc.ingest(db, body.get("channel", "WEB_CHAT"), actor_handle,
                                   body.get("text", ""), body.get("provider_message_id"),
                                   None, ctx, request.state.correlation_id,
                                   tenant=ctx["tenant_id"],
                                   claimed_customer_id=claimed_id,
                                   force_new=bool(body.get("force_new")))
                conv_id = r["conversation_id"]
            else:
                # append inbound manual
                ConvSvc.ingest(db, body.get("channel", "WEB_CHAT"), actor_handle,
                               body.get("text", ""), body.get("provider_message_id"),
                               None, ctx, request.state.correlation_id,
                               tenant=ctx["tenant_id"],
                               conversation_id=conv_id,
                               claimed_customer_id=claimed_id)
            run_authenticated = authenticated if (is_guest or ctx["role"] == "customer") else None
            result = Orc.run_turn(db, conv_id, body.get("text", ""), request.state.correlation_id,
                                  body.get("channel", "WEB_CHAT"), tenant_id=ctx["tenant_id"],
                                  authenticated=run_authenticated)
            result = {**result, "conversation_id": conv_id,
                      "authenticated": authenticated,
                      "assurance_level": result.get("assurance_level",
                                                    "AL1" if authenticated else "AL0")}
            if is_guest:
                # Issue a fresh signed guest session for the continued public chat.
                result["guest_session"] = issue_guest_session(conv_id, ctx["tenant_id"])
            if ctx["role"] == "customer":
                ledger.state = "COMPLETE"; ledger.response = result; db.commit()
            return result
        except Exception:
            if ctx.get("role") == "customer":
                try:
                    failed = db.query(CustomerRequestRow).filter_by(request_id=locals().get("request_id", "")).first()
                    if failed and failed.state == "PROCESSING":
                        failed.state = "FAILED"; db.commit()
                except Exception: db.rollback()
            raise
        finally:
            db.close()

    @app.get("/v1/customer/conversations")
    async def customer_conversations(limit: int = 20, cursor: str | None = None, search: str | None = None,
                                     ctx=Depends(require_perm("conversation.read"))):
        if ctx["role"] != "customer": raise AppError("E_PROHIBITED", "customer access required")
        if not 1 <= limit <= 50: raise AppError("E_VALIDATION", "limit must be between 1 and 50", customer_message_id="CONV.LIMIT_INVALID")
        search_text = (search or "").strip()
        if len(search_text) > 120:
            raise AppError("E_VALIDATION", "search must not exceed 120 characters", customer_message_id="CONV.SEARCH_INVALID")
        db = SessionLocal()
        try:
            first_message = (db.query(MessageRow.content)
                             .filter(MessageRow.conversation_id == ConversationRow.conversation_id,
                                     MessageRow.direction == "INBOUND")
                             .order_by(MessageRow.sequence_no.asc(), MessageRow.occurred_at.asc())
                             .limit(1).correlate(ConversationRow).scalar_subquery())
            latest_message = (db.query(MessageRow.content)
                              .filter(MessageRow.conversation_id == ConversationRow.conversation_id)
                              .order_by(MessageRow.occurred_at.desc(), MessageRow.sequence_no.desc())
                              .limit(1).correlate(ConversationRow).scalar_subquery())
            query = db.query(ConversationRow).filter_by(tenant_id=ctx["tenant_id"], customer_id=ctx["actor_id"])
            if search_text:
                pattern = f"%{search_text}%"
                query = query.filter(or_(first_message.ilike(pattern), latest_message.ilike(pattern)))
            if cursor:
                try:
                    stamp, conv_cursor = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode().split("|", 1)
                    boundary = datetime.fromisoformat(stamp)
                except Exception: raise AppError("E_VALIDATION", "invalid cursor", customer_message_id="CONV.CURSOR_INVALID")
                query = query.filter((ConversationRow.last_activity_at < boundary) | ((ConversationRow.last_activity_at == boundary) & (ConversationRow.conversation_id < conv_cursor)))
            rows = (query.add_columns(first_message.label("title"), latest_message.label("preview"))
                    .order_by(ConversationRow.last_activity_at.desc(), ConversationRow.conversation_id.desc())
                    .limit(limit + 1).all())
            more = len(rows) > limit; rows = rows[:limit]
            next_cursor = None
            if more and rows:
                last = rows[-1][0]
                raw = f"{last.last_activity_at.isoformat()}|{last.conversation_id}".encode()
                next_cursor = base64.urlsafe_b64encode(raw).decode().rstrip("=")
            def summary(text: str | None, fallback: str, max_length: int) -> str:
                normalized = " ".join((text or "").split()) or fallback
                return normalized if len(normalized) <= max_length else normalized[:max_length - 3].rstrip() + "..."

            return {"items": [{"conversation_id": row.conversation_id, "status": row.status, "language": row.language,
                               "origin_channel": row.origin_channel, "current_channel": row.current_channel,
                               "created_at": row.created_at.isoformat(), "last_activity_at": row.last_activity_at.isoformat(),
                               "title": summary(title, "Percakapan layanan", 80),
                               "preview": summary(preview, "Belum ada pesan", 120)}
                              for row, title, preview in rows],
                    "next_cursor": next_cursor}
        finally: db.close()

    # ---- Unit 06: Customer Complaint & Ticket Submission APIs ----
    @app.post("/v1/customer/complaints")
    async def customer_submit_complaint(body: dict, request: Request,
                                        ctx=Depends(require_perm("conversation.write"))):
        if ctx["role"] != "customer":
            raise AppError("E_PROHIBITED", "customer access required")

        category = str(body.get("category") or "GENERAL").strip().upper()
        title = str(body.get("title") or "").strip()
        description = str(body.get("description") or "").strip()
        reference = str(body.get("reference") or "").strip() or None
        conversation_id = body.get("conversation_id")

        if not description or len(description) < 5:
            raise AppError("E_VALIDATION", "deskripsi pengaduan minimal 5 karakter", customer_message_id="COMPLAINT.DESC_TOO_SHORT")
        if not title:
            title = f"Pengaduan {category.replace('_', ' ').title()}"

        db = SessionLocal()
        try:
            from .cases import CreateTicketIn
            from .store import create_ticket_db
            from .conversation import ingest

            if not conversation_id:
                ingest_res = ingest(
                    db,
                    channel="WEB_CHAT",
                    from_handle=ctx["actor_id"],
                    text=f"[Pengaduan Resmi] {title}: {description}",
                    claimed_customer_id=ctx["actor_id"],
                    tenant=ctx["tenant_id"],
                    corr=request.state.correlation_id,
                )
                conversation_id = ingest_res["conversation_id"]

            ticket_in = CreateTicketIn(
                conversation_id=conversation_id,
                customer_id=ctx["actor_id"],
                type=category,
                sub_type=reference,
                priority="HIGH" if category in ("TRANSACTION_DISPUTE", "CARD_ISSUE") else "NORMAL",
                description=f"{title}\n{description}" + (f"\nReferensi: {reference}" if reference else ""),
                source_channel="WEB_CHAT",
            )
            created = create_ticket_db(db, ticket_in, ctx, request.state.correlation_id, tenant=ctx["tenant_id"])
            return created
        finally:
            db.close()

    @app.get("/v1/customer/complaints")
    async def customer_list_complaints(limit: int = 50,
                                       ctx=Depends(require_perm("conversation.read"))):
        if ctx["role"] != "customer":
            raise AppError("E_PROHIBITED", "customer access required")
        db = SessionLocal()
        try:
            from ..core.ids import short_reference
            q = db.query(BModels.TicketRow).filter_by(tenant_id=ctx["tenant_id"], customer_id=ctx["actor_id"])
            items = q.order_by(BModels.TicketRow.created_at.desc()).limit(limit).all()

            results = []
            for t in items:
                sla_row = db.query(BModels.SlaRecordRow).filter_by(object_id=t.ticket_id, tenant_id=ctx["tenant_id"]).first()
                results.append({
                    "ticket_id": t.ticket_id,
                    "customer_reference": short_reference("ticket", t.ticket_id),
                    "conversation_id": t.conversation_id,
                    "category": t.type,
                    "sub_type": t.sub_type,
                    "priority": t.priority,
                    "status": t.status,
                    "description": t.description,
                    "created_at": t.created_at.isoformat() if t.created_at else None,
                    "resolution_due_at": sla_row.resolution_due_at.isoformat() if sla_row and sla_row.resolution_due_at else None,
                })
            return results
        finally:
            db.close()

    # ---- Read-model I-11 (TRD §7.3) — A produksi, B konsumsi ----
    @app.get("/v1/conversations/{conv_id}/read-model")
    async def read_model(conv_id: str, request: Request, limit: int = 50, cursor: str | None = None,
                         ctx=Depends(optional_principal)):
        db = SessionLocal()
        try:
            is_guest = ctx is None
            if is_guest:
                guest_tenant = guest_tenant_id()
                guest_token = request.headers.get("X-Guest-Session", "").strip()
                if not verify_guest_session(guest_token, conv_id, guest_tenant):
                    raise AppError("E_UNAUTHORISED", "guest session required",
                                   customer_message_id="CONV.GUEST_SESSION_REQUIRED")
                ctx = {"actor_id": "guest_customer", "identity_type": "guest", "role": "customer",
                       "tenant_id": guest_tenant, "permissions": {"conversation.read"}}
            # Staff still need the conversation.read permission; guest access is
            # handled above through the signed guest session only.
            if ctx["role"] != "customer" and "conversation.read" not in ctx.get("permissions", set()):
                raise _forbidden(ctx["role"], "conversation.read")
            c = db.query(ConversationRow).filter_by(conversation_id=conv_id).first()
            if not c:
                raise AppError("E_NOT_FOUND", "conversation not found", customer_message_id="CONV.NOT_FOUND")
            if c.tenant_id != ctx["tenant_id"]:
                raise AppError("E_NOT_FOUND", "conversation not found", customer_message_id="CONV.NOT_FOUND")
            if ctx["role"] == "customer":
                if not is_guest and c.customer_id != ctx["actor_id"]:
                    raise AppError("E_NOT_FOUND", "conversation not found", customer_message_id="CONV.NOT_FOUND")
                elif is_guest and c.customer_id is not None and c.customer_id != "guest_customer":
                    raise AppError("E_NOT_FOUND", "conversation not found", customer_message_id="CONV.NOT_FOUND")
            sess = db.query(ChannelSessionRow).filter_by(conversation_id=conv_id).all()
            msgs_query = db.query(MessageRow).filter_by(conversation_id=conv_id).order_by(MessageRow.sequence_no, MessageRow.message_id)
            ints = db.query(IntentRow).filter_by(conversation_id=conv_id).all()
            cases = db.query(BModels.CaseRow).filter_by(origin_conversation_id=conv_id).all()
            if ctx["role"] == "customer":
                if not 1 <= limit <= 100:
                    raise AppError("E_VALIDATION", "limit must be between 1 and 100", customer_message_id="CONV.LIMIT_INVALID")
                start_sequence, start_message = -1, ""
                if cursor:
                    try:
                        raw_cursor = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
                        sequence_text, start_message = raw_cursor.split("|", 1)
                        start_sequence = int(sequence_text)
                        if start_sequence < 0 or not start_message: raise ValueError("invalid cursor")
                    except Exception: raise AppError("E_VALIDATION", "invalid cursor", customer_message_id="CONV.CURSOR_INVALID")
                if cursor:
                    msgs_query = msgs_query.filter(or_(MessageRow.sequence_no > start_sequence,
                        and_(MessageRow.sequence_no == start_sequence, MessageRow.message_id > start_message)))
                msgs = msgs_query.limit(limit + 1).all()
                more = len(msgs) > limit
                msgs = msgs[:limit]
                next_cursor = base64.urlsafe_b64encode(f"{msgs[-1].sequence_no}|{msgs[-1].message_id}".encode()).decode().rstrip("=") if more and msgs else None
                return {"conversation": {"conversation_id": c.conversation_id, "status": c.status,
                                         "language": c.language},
                        "messages": [{"message_id": m.message_id, "sequence_no": m.sequence_no, "channel": m.channel, "direction": m.direction,
                                      "author_type": m.author_type, "content": m.content, "language": m.language,
                                      "occurred_at": m.occurred_at.isoformat(), "citations": m.citations}
                                     for m in msgs], "next_cursor": next_cursor}
            msgs = msgs_query.all()
            return {"conversation": {"conversation_id": c.conversation_id, "status": c.status,
                                     "language": c.language, "vulnerability_flag": c.vulnerability_flag,
                                     "reopen_count": c.reopen_count},
                    "customer": {"customer_id": c.customer_id},
                    "channel_sessions": [{"channel": s.channel, "assurance_level": s.assurance_level,
                                          "al_method": s.al_method, "lock_state": s.lock_state} for s in sess],
                    "messages": [{"sequence_no": m.sequence_no, "channel": m.channel, "direction": m.direction,
                                  "author_type": m.author_type, "content": m.content,
                                  "citations": m.citations, "tool_call_ids": m.tool_call_ids} for m in msgs],
                    "intents": [{"intent_code": i.intent_code, "confidence": i.confidence,
                                 "decision": i.decision} for i in ints],
                    "linked_objects": {"case_ids": [x.case_id for x in cases]},
                    "open_items": []}
        finally:
            db.close()

    # ---- AUTH (FR-AUTH) ----
    @app.post("/v1/auth/identify")
    async def auth_identify(body: dict, request: Request, ctx=Depends(require_perm("conversation.write"))):
        db = SessionLocal()
        try:
            s = authorized_session(db, body["channel_session_id"], ctx)
            if not s: raise AppError("E_NOT_FOUND", "session not found", customer_message_id="AUTH.SESSION_INVALID")
            return AuthSvc.identify(db, s, body.get("identifier", ""), request.state.correlation_id)
        finally:
            db.close()

    @app.post("/v1/auth/challenge")
    async def auth_challenge(body: dict, request: Request, ctx=Depends(require_perm("conversation.write"))):
        db = SessionLocal()
        try:
            s = authorized_session(db, body["channel_session_id"], ctx)
            if not s: raise AppError("E_NOT_FOUND", "session not found", customer_message_id="AUTH.SESSION_INVALID")
            return AuthSvc.challenge(
                s,
                body.get("purpose", "AL2"),
                request.state.correlation_id,
                channel=body.get("channel", "REGISTERED_EMAIL"),
                db=db,
                tenant_id=ctx["tenant_id"],
                recipient_email=body.get("recipient_email"),
            )
        finally:
            db.close()

    @app.post("/v1/auth/verify")
    async def auth_verify(body: dict, request: Request, ctx=Depends(require_perm("conversation.write"))):
        db = SessionLocal()
        try:
            s = authorized_session(db, body["channel_session_id"], ctx)
            if not s: raise AppError("E_NOT_FOUND", "session not found", customer_message_id="AUTH.SESSION_INVALID")
            return AuthSvc.verify(db, s, body["challenge_id"], body["code"], request.state.correlation_id)
        finally:
            db.close()

    @app.post("/v1/auth/consent")
    async def auth_consent(body: dict, request: Request, ctx=Depends(require_perm("conversation.write"))):
        db = SessionLocal()
        try:
            conversation_id = body.get("conversation_id", "")
            conversation = db.query(ConversationRow).filter_by(conversation_id=conversation_id,
                                                                tenant_id=ctx["tenant_id"]).first()
            if not conversation or (ctx["role"] == "customer" and conversation.customer_id != ctx["actor_id"]):
                raise AppError("E_NOT_FOUND", "conversation not found", customer_message_id="CONV.NOT_FOUND")
            customer_id = ctx["actor_id"] if ctx["role"] == "customer" else body.get("customer_id")
            return AuthSvc.record_consent(customer_id, conversation_id,
                                      body.get("purpose", "QA_REVIEW"), body.get("granted", True),
                                      body.get("text_version", "v1"), request.state.correlation_id,
                                      db=db, tenant_id=ctx["tenant_id"])
        finally:
            db.close()

    # ---- Customer chat access controls: guest claim, step-up OTP, consent ----
    CONSENT_PURPOSES = {"SENSITIVE_REQUEST", "HIGH_RISK_ACTION", "QA_REVIEW"}
    STEPUP_PURPOSES = {"SENSITIVE_REQUEST", "AL2", "HIGH_RISK", "AL3", "T3", "T4"}

    @app.post("/v1/customer/guest-session/claim")
    async def claim_guest_session(body: dict, request: Request,
                                  ctx=Depends(require_perm("conversation.read"))):
        if ctx["role"] != "customer":
            raise AppError("E_PROHIBITED", "customer access required")
        conversation_id = str(body.get("conversation_id") or "").strip()
        guest_token = str(body.get("guest_session_token") or "").strip()
        if not conversation_id or not guest_token:
            raise AppError("E_VALIDATION", "conversation_id and guest_session_token are required",
                           customer_message_id="CONV.GUEST_SESSION_REQUIRED")
        db = SessionLocal()
        try:
            conversation = db.query(ConversationRow).filter_by(
                conversation_id=conversation_id, tenant_id=ctx["tenant_id"]).first()
            if not conversation:
                raise AppError("E_NOT_FOUND", "conversation not found", customer_message_id="CONV.NOT_FOUND")
            if not _claim_guest_conversation(db, conversation, ctx, guest_token,
                                            request.state.correlation_id):
                raise AppError("E_NOT_FOUND", "conversation not found", customer_message_id="CONV.NOT_FOUND")
            return {"conversation_id": conversation_id, "claimed": True,
                    "assurance_level": "AL1"}
        finally:
            db.close()

    @app.get("/v1/customer/chat/session")
    async def customer_chat_session(conversation_id: str, request: Request,
                                    ctx=Depends(require_perm("conversation.read"))):
        if ctx["role"] != "customer":
            raise AppError("E_PROHIBITED", "customer access required")
        db = SessionLocal()
        try:
            conversation = _owned_customer_conversation(db, conversation_id, ctx)
            sess = (db.query(ChannelSessionRow)
                    .filter_by(conversation_id=conversation.conversation_id, channel="WEB_CHAT")
                    .order_by(ChannelSessionRow.started_at.desc()).first())
            al = AuthSvc.check_session(sess) if sess else "AL1"
            if al == "AL0":
                al = "AL1"
            return {"conversation_id": conversation.conversation_id,
                    "authenticated": True, "assurance_level": al,
                    "al_expires_at": sess.al_expires_at.isoformat() if sess and sess.al_expires_at else None,
                    "authentication_method": sess.al_method if sess else ["SESSION_LOGIN"],
                    "session_lock": sess.lock_state if sess else "NONE"}
        finally:
            db.close()

    @app.post("/v1/customer/chat/step-up/challenge")
    async def customer_step_up_challenge(body: dict, request: Request,
                                         ctx=Depends(require_perm("conversation.write"))):
        if ctx["role"] != "customer":
            raise AppError("E_PROHIBITED", "customer access required")
        conversation_id = str(body.get("conversation_id") or "").strip()
        purpose = str(body.get("purpose") or "SENSITIVE_REQUEST").upper()
        if purpose not in STEPUP_PURPOSES:
            raise AppError("E_VALIDATION", "unsupported verification purpose",
                           customer_message_id="AUTH.PURPOSE_INVALID")
        db = SessionLocal()
        try:
            conversation = _owned_customer_conversation(db, conversation_id, ctx)
            sess = (db.query(ChannelSessionRow)
                    .filter_by(conversation_id=conversation.conversation_id, channel="WEB_CHAT")
                    .order_by(ChannelSessionRow.started_at.desc()).first())
            if not sess:
                raise AppError("E_NOT_FOUND", "session not found", customer_message_id="AUTH.SESSION_INVALID")
            result = AuthSvc.challenge(
                sess,
                purpose,
                request.state.correlation_id,
                channel=str(body.get("channel") or "REGISTERED_EMAIL"),
                simulate_delivery=_otp_simulation_enabled(),
                db=db,
                tenant_id=ctx["tenant_id"],
                recipient_email=body.get("recipient_email"),
            )
            result["conversation_id"] = conversation.conversation_id
            result["method"] = "STEP_UP_OTP"
            result["max_attempts"] = AuthSvc.MAX_ATTEMPTS
            audit_svc.emit(ctx["tenant_id"], request.state.correlation_id, "CUSTOMER", ctx["actor_id"],
                           "auth.step_up_requested", "conversation", conversation.conversation_id,
                           "identity-svc", conversation_id=conversation.conversation_id,
                           after={"purpose": purpose})
            return result
        finally:
            db.close()

    @app.post("/v1/customer/chat/step-up/verify")
    async def customer_step_up_verify(body: dict, request: Request,
                                      ctx=Depends(require_perm("conversation.write"))):
        if ctx["role"] != "customer":
            raise AppError("E_PROHIBITED", "customer access required")
        conversation_id = str(body.get("conversation_id") or "").strip()
        challenge_id = str(body.get("challenge_id") or "").strip()
        code = str(body.get("code") or "").strip()
        if not challenge_id or not code:
            raise AppError("E_VALIDATION", "challenge_id and code are required",
                           customer_message_id="AUTH.CODE_REQUIRED")
        db = SessionLocal()
        try:
            conversation = _owned_customer_conversation(db, conversation_id, ctx)
            sess = (db.query(ChannelSessionRow)
                    .filter_by(conversation_id=conversation.conversation_id, channel="WEB_CHAT")
                    .order_by(ChannelSessionRow.started_at.desc()).first())
            if not sess:
                raise AppError("E_NOT_FOUND", "session not found", customer_message_id="AUTH.SESSION_INVALID")
            result = AuthSvc.verify(db, sess, challenge_id, code, request.state.correlation_id)
            if result.get("verified"):
                try:
                    ConvSvc.transition(db, conversation.conversation_id, "ACTIVE_AI",
                                       "step_up_verified",
                                       {"actor_type": "CUSTOMER", "actor_id": ctx["actor_id"]},
                                       request.state.correlation_id)
                except Exception:
                    db.rollback()
            return result
        finally:
            db.close()

    @app.post("/v1/customer/chat/consent")
    async def customer_chat_consent(body: dict, request: Request,
                                    ctx=Depends(require_perm("conversation.write"))):
        if ctx["role"] != "customer":
            raise AppError("E_PROHIBITED", "customer access required")
        conversation_id = str(body.get("conversation_id") or "").strip()
        purpose = str(body.get("purpose") or "SENSITIVE_REQUEST").upper()
        if purpose not in CONSENT_PURPOSES:
            raise AppError("E_VALIDATION", "unsupported consent purpose",
                           customer_message_id="AUTH.PURPOSE_INVALID")
        if not isinstance(body.get("granted"), bool):
            raise AppError("E_VALIDATION", "granted must be a boolean",
                           customer_message_id="AUTH.CONSENT_INVALID")
        db = SessionLocal()
        try:
            conversation = _owned_customer_conversation(db, conversation_id, ctx)
            sess = (db.query(ChannelSessionRow)
                    .filter_by(conversation_id=conversation.conversation_id, channel="WEB_CHAT")
                    .order_by(ChannelSessionRow.started_at.desc()).first())
            al = AuthSvc.check_session(sess) if sess else "AL1"
            return AuthSvc.record_consent(
                ctx["actor_id"], conversation.conversation_id, purpose, bool(body.get("granted")),
                str(body.get("text_version") or "v1"), request.state.correlation_id,
                al=al, db=db, tenant_id=ctx["tenant_id"])
        finally:
            db.close()

    @app.get("/v1/customer/chat/consents")
    async def customer_chat_consents(conversation_id: str, request: Request,
                                     ctx=Depends(require_perm("conversation.read"))):
        if ctx["role"] != "customer":
            raise AppError("E_PROHIBITED", "customer access required")
        db = SessionLocal()
        try:
            conversation = _owned_customer_conversation(db, conversation_id, ctx)
            return {
                "conversation_id": conversation.conversation_id,
                "items": AuthSvc.list_consents(db, conversation.conversation_id, ctx["tenant_id"]),
            }
        finally:
            db.close()

    # ---- KM (FR-KM) ----
    @app.post("/v1/knowledge/articles")
    async def km_create(body: dict, request: Request, ctx=Depends(require_perm("knowledge.write"))):
        db = SessionLocal()
        try:
            return KmSvc.create_article(db, body["title"], body["body"], body.get("language", "id"),
                                        body.get("intents", []), body.get("access_level", "CUSTOMER"),
                                        body.get("expires_at"), request.state.correlation_id, ctx["tenant_id"],
                                        status=body.get("status", "PUBLISHED"), ctx=ctx)
        finally:
            db.close()

    @app.get("/v1/knowledge/articles")
    async def km_list_articles(status: str | None = None,
                               ctx=Depends(require_human_perm("knowledge.read"))):
        db = SessionLocal()
        try:
            return {"items": KmSvc.list_articles(db, ctx["tenant_id"], status)}
        finally:
            db.close()

    @app.get("/v1/knowledge/articles/{article_id}")
    async def km_get_article(article_id: str,
                             ctx=Depends(require_human_perm("knowledge.read"))):
        db = SessionLocal()
        try:
            art = KmSvc.get_article(db, article_id, ctx["tenant_id"])
            if not art:
                raise AppError("E_NOT_FOUND", "artikel tidak ditemukan",
                               customer_message_id="KM.ARTICLE_NOT_FOUND")
            return art
        finally:
            db.close()

    @app.post("/v1/knowledge/articles/{article_id}/versions")
    async def km_create_article_version(article_id: str, body: dict, request: Request,
                                        ctx=Depends(require_human_perm("knowledge.write"))):
        db = SessionLocal()
        try:
            return KmSvc.create_article_version(
                db, article_id, body.get("body", ""), body.get("expires_at"), ctx,
                corr=request.state.correlation_id, tenant_id=ctx["tenant_id"],
                title=body.get("title"), access_level=body.get("access_level"),
            )
        finally:
            db.close()

    @app.post("/v1/knowledge/articles/{article_id}/versions/{version_id}/transition")
    async def km_transition_article_version(article_id: str, version_id: str, body: dict, request: Request,
                                            ctx=Depends(require_human_perm("knowledge.write"))):
        db = SessionLocal()
        try:
            return KmSvc.transition_article_version(
                db, article_id, version_id, body.get("target_status", ""), ctx,
                corr=request.state.correlation_id, tenant_id=ctx["tenant_id"],
                note=body.get("note", ""),
            )
        finally:
            db.close()

    @app.get("/v1/knowledge/search")
    async def km_search(q: str, lang: str = "id", audience: str | None = None, request: Request = None,
                        ctx=Depends(require_perm("knowledge.read"))):
        db = SessionLocal()
        try:
            if audience is None:
                for_agent = ctx["role"] in ("cs_agent", "supervisor")
            elif audience.lower() == "customer":
                for_agent = False
            elif audience.lower() == "internal":
                if ctx["role"] == "customer":
                    raise _forbidden(ctx["role"], "knowledge.internal")
                for_agent = True
            else:
                raise AppError("E_VALIDATION", "audience must be customer or internal",
                               customer_message_id="KM.AUDIENCE_INVALID")
            res = KmSvc.search(db, q, lang, for_agent, request.state.correlation_id if request else "COR-?", ctx["tenant_id"])
            return {**res, "citations": KmSvc.cite(res.get("results", []))}
        finally:
            db.close()

    # ---- KM: dokumen unggahan (FR-KM, Unit 11) ----
    @app.post("/v1/knowledge/documents/upload")
    async def km_upload_document(file: UploadFile = File(...), request: Request = None,
                                 ctx=Depends(require_human_perm("knowledge.document.ingest"))):
        db = SessionLocal()
        try:
            data = await file.read()
            filename = file.filename or "dokumen"
            result = KmSvc.ingest_document(db, data, filename, ctx,
                                           request.state.correlation_id if request else "COR-?",
                                           ctx["tenant_id"])
            _log_knowledge_diagnostic(db, ctx["tenant_id"], "upload", result.get("status", "unknown"))
            status_code = 200 if result.get("status") in ("ready",) and not result.get("replayed") else 200
            if result.get("status") == "failed":
                from fastapi.responses import JSONResponse
                return JSONResponse(status_code=422, content=result)
            return result
        except Exception as exc:
            _log_knowledge_diagnostic(db, ctx["tenant_id"], "upload", getattr(exc, "error_code", "error"))
            raise
        finally:
            db.close()

    @app.get("/v1/knowledge/documents")
    async def km_list_documents(status: str | None = None, request: Request = None,
                                ctx=Depends(require_human_perm("knowledge.read"))):
        db = SessionLocal()
        try:
            items = KmSvc.list_documents(db, ctx["tenant_id"], status)
            _log_knowledge_diagnostic(db, ctx["tenant_id"], "list", "ok")
            return {"items": items}
        finally:
            db.close()

    @app.get("/v1/knowledge/documents/{document_id}")
    async def km_get_document(document_id: str, request: Request = None,
                              ctx=Depends(require_human_perm("knowledge.read"))):
        db = SessionLocal()
        try:
            doc = KmSvc.get_document(db, document_id, ctx["tenant_id"])
            if not doc:
                raise AppError("E_NOT_FOUND", "dokumen tidak ditemukan",
                               customer_message_id="KM.DOCUMENT_NOT_FOUND")
            return doc
        finally:
            db.close()

    @app.post("/v1/knowledge/documents/{document_id}/retry")
    async def km_retry_document(document_id: str, request: Request = None,
                                ctx=Depends(require_human_perm("knowledge.document.ingest"))):
        db = SessionLocal()
        try:
            result = KmSvc.retry_document(db, document_id, ctx,
                                          request.state.correlation_id if request else "COR-?",
                                          ctx["tenant_id"])
            if result.get("status") == "failed":
                from fastapi.responses import JSONResponse
                return JSONResponse(status_code=422, content=result)
            return result
        finally:
            db.close()

    @app.put("/v1/knowledge/documents/{document_id}")
    @app.patch("/v1/knowledge/documents/{document_id}")
    async def km_update_document(document_id: str, body: dict, request: Request = None,
                                 ctx=Depends(require_human_perm("knowledge.document.ingest"))):
        db = SessionLocal()
        try:
            if not isinstance(body, dict):
                raise AppError("E_VALIDATION", "format permintaan tidak valid", customer_message_id="KM.INVALID_BODY")
            result = KmSvc.update_document(
                db, document_id, ctx,
                title=body.get("title"),
                content=body.get("content"),
                corr=request.state.correlation_id if request else "COR-?",
                tenant_id=ctx["tenant_id"],
            )
            _log_knowledge_diagnostic(db, ctx["tenant_id"], "update", result.get("status", "ok"))
            return result
        finally:
            db.close()

    @app.post("/v1/knowledge/documents/{document_id}/replace")
    async def km_replace_document_file(document_id: str, file: UploadFile = File(...),
                                       title: str | None = Form(None), request: Request = None,
                                       ctx=Depends(require_human_perm("knowledge.document.ingest"))):
        db = SessionLocal()
        try:
            data = await file.read()
            filename = file.filename or "dokumen"
            result = KmSvc.update_document(
                db, document_id, ctx,
                title=title,
                file_data=data,
                filename=filename,
                corr=request.state.correlation_id if request else "COR-?",
                tenant_id=ctx["tenant_id"],
            )
            _log_knowledge_diagnostic(db, ctx["tenant_id"], "replace", result.get("status", "ok"))
            return result
        finally:
            db.close()

    @app.delete("/v1/knowledge/documents/{document_id}")
    async def km_delete_document(document_id: str, request: Request = None,
                                 ctx=Depends(require_human_perm("knowledge.document.ingest"))):
        db = SessionLocal()
        try:
            result = KmSvc.delete_document(
                db, document_id, ctx,
                corr=request.state.correlation_id if request else "COR-?",
                tenant_id=ctx["tenant_id"],
            )
            _log_knowledge_diagnostic(db, ctx["tenant_id"], "delete", "ok")
            return result
        finally:
            db.close()

    @app.post("/v1/knowledge/documents/{document_id}/archive")
    async def km_archive_document(document_id: str, request: Request = None,
                                  ctx=Depends(require_human_perm("knowledge.document.ingest"))):
        db = SessionLocal()
        try:
            result = KmSvc.archive_document(
                db, document_id, ctx,
                corr=request.state.correlation_id if request else "COR-?",
                tenant_id=ctx["tenant_id"],
            )
            _log_knowledge_diagnostic(db, ctx["tenant_id"], "archive", result.get("status", "ok"))
            return result
        finally:
            db.close()

    @app.post("/v1/knowledge/documents/{document_id}/restore")
    async def km_restore_document(document_id: str, request: Request = None,
                                  ctx=Depends(require_human_perm("knowledge.document.ingest"))):
        db = SessionLocal()
        try:
            result = KmSvc.restore_document(
                db, document_id, ctx,
                corr=request.state.correlation_id if request else "COR-?",
                tenant_id=ctx["tenant_id"],
            )
            _log_knowledge_diagnostic(db, ctx["tenant_id"], "restore", result.get("status", "ok"))
            return result
        finally:
            db.close()

    # ---- TOOL registry + invoke (FR-TOOL) ----
    @app.get("/v1/tools/registry")
    async def tool_registry(ctx=Depends(require_perm("tool.invoke"))):
        _ = ctx
        return {"tools": [{"name": k, **v} for k, v in Gw.REGISTRY.items()],
                "prohibited": sorted(Gw.PROHIBITED)}

    @app.post("/v1/tools/invoke")
    async def tool_invoke(body: dict, request: Request, ctx=Depends(require_perm("tool.invoke"))):
        from datetime import datetime, timezone
        from . import approvals as ApSvc

        db = SessionLocal()
        try:
            tool, args = body["tool_name"], body.get("arguments", {})
            conv = body.get("conversation_id", "CNV-?")
            if not db.query(ConversationRow).filter_by(conversation_id=conv, tenant_id=ctx["tenant_id"]).first():
                raise AppError("E_NOT_FOUND", "conversation not found", customer_message_id="CONV.NOT_FOUND")
            sess = db.query(ChannelSessionRow).filter_by(conversation_id=conv).order_by(ChannelSessionRow.started_at.desc()).first()
            al = sess.assurance_level if sess else "AL0"
            dec = Gw.evaluate(tool, args, al, ctx, request.state.correlation_id, conv)
            approval_id = body.get("approval_id")
            approval_row = None
            if dec["decision"] == "ALLOW_WITH_APPROVAL":
                if not approval_id:
                    return {"decision": dec, "executed": False, "approval_required": True}
                approval_row = ApSvc.check_hash_for_execution(
                    db, approval_id, args, tenant_id=ctx["tenant_id"], expected_tool_name=tool
                )
            elif dec["decision"] != "ALLOW":
                return {"decision": dec, "executed": False}
            elif approval_id:
                approval_row = ApSvc.check_hash_for_execution(
                    db, approval_id, args, tenant_id=ctx["tenant_id"], expected_tool_name=tool
                )

            hit = None if approval_row else Gw.idem_lookup(conv, tool, args)
            if hit:
                Gw.record_call(conv, tool, args, "REPLAYED", request.state.correlation_id, dec["policy_decision_id"])
                return {"decision": dec, "executed": True, "replayed": True, "result": hit}
            try:
                if tool == "customer_profile_lookup":
                    res = Sim.profile_lookup(args.get("customer_id", "?"), request.state.correlation_id)
                elif tool == "account_lookup":
                    res = Sim.account_lookup(args.get("ref", ""), request.state.correlation_id)
                elif tool == "transaction_lookup":
                    res = Sim.transaction_lookup(args.get("ref", ""), request.state.correlation_id)
                elif tool == "card_status_update":
                    res = Sim.card_block(args.get("last4", "4821"), args.get("action", "TEMP_BLOCK"), request.state.correlation_id)
                elif tool == "card_limit_update":
                    res = Sim.card_limit_update(args.get("last4", "4821"), args.get("daily_limit", 0), request.state.correlation_id)
                else:
                    res = {"ok": True}
            except Exception as exc:
                err_code = exc.error_code if isinstance(exc, AppError) else "E_UPSTREAM"
                Gw.record_call(conv, tool, args, "FAILED", request.state.correlation_id, dec["policy_decision_id"], err=err_code)
                if approval_row is not None:
                    approval_row.execution_status = "FAILED"
                    approval_row.executed_by = ctx["actor_id"]
                    approval_row.executed_at = datetime.now(timezone.utc)
                    approval_row.execution_error = str(exc)
                    approval_row.execution_correlation_id = request.state.correlation_id
                    db.commit()
                    audit_svc.emit(
                        ctx["tenant_id"], request.state.correlation_id, ctx["actor_type"], ctx["actor_id"],
                        "approval.execution_failed", "approval", approval_row.approval_id, "tool-gateway",
                        conversation_id=conv, approval_id=approval_row.approval_id,
                        result="FAILED", error_code=err_code,
                    )
                raise
            Gw.record_call(conv, tool, args, "SUCCESS", request.state.correlation_id, dec["policy_decision_id"])
            if approval_row is not None:
                approval_row.execution_status = "EXECUTED"
                approval_row.executed_by = ctx["actor_id"]
                approval_row.executed_at = datetime.now(timezone.utc)
                approval_row.execution_result = res
                approval_row.execution_error = None
                approval_row.execution_correlation_id = request.state.correlation_id
                db.commit()
                audit_svc.emit(
                    ctx["tenant_id"], request.state.correlation_id, ctx["actor_type"], ctx["actor_id"],
                    "approval.executed", "approval", approval_row.approval_id, "tool-gateway",
                    conversation_id=conv, approval_id=approval_row.approval_id,
                    result="OK",
                )
            Gw.idem_store(conv, tool, args, res)
            return {"decision": dec, "executed": True, "result": res}
        finally:
            db.close()

    # ---- CRM lookup/update/list + evidence link (tool milik B yang belum ada) ----
    @app.get("/v1/tickets")
    async def ticket_list(request: Request, conversation_id: str | None = None,
                          status: str | None = None, limit: int = 50,
                          ctx=Depends(require_perm("ticket.read"))):
        _ = request
        db = SessionLocal()
        try:
            from ..core.ids import short_reference
            q = db.query(BModels.TicketRow).filter_by(tenant_id=ctx["tenant_id"])
            if ctx["role"] == "customer":
                q = q.filter_by(customer_id=ctx["actor_id"])
            if conversation_id:
                q = q.filter_by(conversation_id=conversation_id)
            if status:
                q = q.filter_by(status=status)
            items = q.order_by(BModels.TicketRow.created_at.desc()).limit(limit).all()
            return [
                {
                    "ticket_id": t.ticket_id,
                    "customer_reference": short_reference("ticket", t.ticket_id),
                    "customer_id": t.customer_id,
                    "conversation_id": t.conversation_id,
                    "case_id": t.case_id,
                    "type": t.type,
                    "sub_type": t.sub_type,
                    "priority": t.priority,
                    "status": t.status,
                    "description": t.description,
                    "owner_queue": t.owner_queue,
                    "created_at": t.created_at.isoformat() if t.created_at else None,
                }
                for t in items
            ]
        finally:
            db.close()

    @app.get("/v1/tickets/{tid}")
    async def ticket_lookup(tid: str, request: Request, ctx=Depends(require_perm("ticket.read"))):
        _ = request
        db = SessionLocal()
        try:
            from ..core.ids import short_reference
            t = db.query(BModels.TicketRow).filter_by(ticket_id=tid, tenant_id=ctx["tenant_id"]).first()
            if t and ctx["role"] == "customer" and t.customer_id != ctx["actor_id"]: t = None
            if not t: raise AppError("E_NOT_FOUND", "ticket not found", customer_message_id="TICKET.NOT_FOUND")
            return {
                "ticket_id": t.ticket_id,
                "customer_reference": short_reference("ticket", t.ticket_id),
                "customer_id": t.customer_id,
                "conversation_id": t.conversation_id,
                "case_id": t.case_id,
                "status": t.status,
                "type": t.type,
                "priority": t.priority,
                "description": t.description,
                "created_at": t.created_at.isoformat() if t.created_at else None,
            }
        finally:
            db.close()

    @app.patch("/v1/tickets/{tid}")
    async def ticket_update(tid: str, body: dict, request: Request, ctx=Depends(require_perm("ticket.update"))):
        db = SessionLocal()
        try:
            t = db.query(BModels.TicketRow).filter_by(ticket_id=tid, tenant_id=ctx["tenant_id"]).first()
            if not t: raise AppError("E_NOT_FOUND", "ticket not found", customer_message_id="TICKET.NOT_FOUND")
            if "status" in body: t.status = body["status"]
            db.commit()
            audit_svc.emit(ctx["tenant_id"], request.state.correlation_id, ctx["actor_type"], ctx["actor_id"],
                           "ticket.status_changed", "ticket", tid, "ticket-svc")
            return {"ticket_id": tid, "status": t.status}
        finally:
            db.close()

    @app.get("/v1/cases")
    async def case_list(request: Request, conversation_id: str | None = None,
                        status: str | None = None, limit: int = 50,
                        ctx=Depends(require_perm("case.read"))):
        _ = request
        db = SessionLocal()
        try:
            q = db.query(BModels.CaseRow).filter_by(tenant_id=ctx["tenant_id"])
            if ctx["role"] == "customer":
                q = q.filter_by(customer_id=ctx["actor_id"])
            if conversation_id:
                q = q.filter_by(origin_conversation_id=conversation_id)
            if status:
                q = q.filter_by(status=status)
            items = q.order_by(BModels.CaseRow.logged_at.desc()).limit(limit).all()
            return [
                {
                    "case_id": c.case_id,
                    "customer_reference": c.customer_reference,
                    "customer_id": c.customer_id,
                    "conversation_id": c.origin_conversation_id,
                    "category": c.category,
                    "sub_category": c.sub_category,
                    "severity_proposed": c.severity_proposed,
                    "severity_confirmed": c.severity_confirmed,
                    "status": c.status,
                    "customer_visible_status": c.customer_visible_status,
                    "owner_queue": c.owner_queue,
                    "logged_at": c.logged_at.isoformat() if c.logged_at else None,
                }
                for c in items
            ]
        finally:
            db.close()

    @app.get("/v1/cases/{cid}")
    async def case_lookup(cid: str, request: Request, ctx=Depends(require_perm("case.read"))):
        _ = request
        db = SessionLocal()
        try:
            c = db.query(BModels.CaseRow).filter_by(case_id=cid, tenant_id=ctx["tenant_id"]).first()
            if c and ctx["role"] == "customer" and c.customer_id != ctx["actor_id"]: c = None
            if not c: raise AppError("E_NOT_FOUND", "case not found", customer_message_id="CASE.NOT_FOUND")
            return {
                "case_id": c.case_id,
                "customer_reference": c.customer_reference,
                "customer_id": c.customer_id,
                "conversation_id": c.origin_conversation_id,
                "category": c.category,
                "sub_category": c.sub_category,
                "status": c.status,
                "customer_visible_status": c.customer_visible_status,
                "logged_at": c.logged_at.isoformat() if c.logged_at else None,
            }
        finally:
            db.close()

    @app.patch("/v1/cases/{cid}")
    async def case_update(cid: str, body: dict, request: Request, ctx=Depends(require_perm("case.update"))):
        db = SessionLocal()
        try:
            c = db.query(BModels.CaseRow).filter_by(case_id=cid, tenant_id=ctx["tenant_id"]).first()
            if not c: raise AppError("E_NOT_FOUND", "case not found", customer_message_id="CASE.NOT_FOUND")
            if "status" in body:
                c.status = body["status"]
                from .cases import INTERNAL_TO_CUSTOMER
                c.customer_visible_status = INTERNAL_TO_CUSTOMER.get(body["status"], c.customer_visible_status)
            if "severity_confirmed" in body:
                c.severity_confirmed = body["severity_confirmed"]
            db.commit()
            audit_svc.emit(ctx["tenant_id"], request.state.correlation_id, ctx["actor_type"], ctx["actor_id"],
                           "case.status_changed", "case", cid, "case-svc")
            return {"case_id": cid, "status": c.status, "customer_visible_status": c.customer_visible_status}
        finally:
            db.close()

    @app.post("/v1/evidence/upload-link")
    async def evidence_link(body: dict, request: Request, ctx=Depends(require_perm("evidence.request"))):
        return {"upload_url": "/v1/attachments", "evidence_request_id": body.get("evidence_request_id"),
                "ttl_s": 300}

    # ---- SVC bantu: status kasar AL0 vs detail AL2 (BR-SVC-07) ----
    @app.get("/v1/status/{reference}")
    async def status_page(reference: str, request: Request, principal=Depends(optional_principal)):
        from ..modules import store as _  # noqa
        db = SessionLocal()
        try:
            c = db.query(BModels.CaseRow).filter_by(customer_reference=reference).first()
            if not c:
                return {"reference": reference, "status": "UNKNOWN"}
            if principal and (principal["tenant_id"] != c.tenant_id or
                              (principal["role"] == "customer" and principal["actor_id"] != c.customer_id)):
                return {"reference": reference, "status": "UNKNOWN"}
            return {"reference": reference, "status": c.customer_visible_status}
        finally:
            db.close()

    # ---- chaos/sim profile ----
    @app.post("/internal/sim-profile")
    async def sim_profile(body: dict, request: Request, ctx=Depends(require_perm("sla.read"))):
        _ = request
        if ctx["identity_type"] != "human" or ctx["role"] not in {"supervisor", "admin"}:
            from ..core.rbac import _forbidden
            raise _forbidden(ctx["role"], "human.simulation.configure")
        Sim.PROFILE["value"] = body.get("profile", "healthy")
        return {"sim_profile": Sim.PROFILE["value"]}

    return app
