"""FR-AUTH-001..010 [A]: model AL, identifikasi, OTP simulasi, step-up AL3,
lockout, TTL sesi, consent per-tujuan, anti-enumerasi. TRD §4.4."""
from __future__ import annotations
import datetime, hashlib, secrets, time
from sqlalchemy.orm import Session
from ..core.ids import new_id
from ..core import audit as audit_svc
from ..core.errors import AppError
from .models_a import ChannelSessionRow

TTL = {"AL1": 30*60, "AL2": 15*60, "AL3": 5*60}  # detik idle; sesi absolut 8 jam
SESSION_ABS_H = 8
MAX_ATTEMPTS = 3
LOCK_S = 15*60
_unlock: dict[str, float] = {}
_attempts: dict[str, int] = {}
_challenges: dict[str, dict] = {}  # challenge_id -> {code_hash, exp, channel_session_id, purpose}
_consents: list[dict] = []

def _now(): return datetime.datetime.now(datetime.timezone.utc)

def _locked(sess_id: str) -> bool:
    return _unlock.get(sess_id, 0) > time.time()

def _session_locked(sess: ChannelSessionRow) -> bool:
    until = sess.locked_until
    if until and until.replace(tzinfo=datetime.timezone.utc).timestamp() > time.time():
        return True
    return _locked(sess.channel_session_id)

def required_al_for(op: str) -> str:
    if op in ("balance", "transaction_history", "statement", "card_block"): return "AL2"
    if op in ("limit_change", "profile_update", "fraud_report"): return "AL3"
    return "AL0"

def evaluate(session_al: str, required: str) -> bool:
    order = ["AL0", "AL1", "AL2", "AL3"]
    return order.index(session_al) >= order.index(required)

def identify(db: Session, sess: ChannelSessionRow, identifier: str, corr: str) -> dict:
    """FR-AUTH-002: cocok tepat satu -> AL1; nol/ganda -> AL0 generik (BR-AUTH-03)."""
    now = _now()
    if _session_locked(sess):
        raise AppError("E_RATE_LIMIT", "session locked, try later",
                       customer_message_id="AUTH.LOCKED")
    # anti-enumerasi: waktu respons dinormalisasi >=250ms
    t0 = time.time()
    matched = None
    if identifier and "@" not in identifier:
        matched = identifier  # token sesi web terautentikasi -> 1 nasabah
    elif identifier and "," not in identifier and identifier.strip():
        matched = identifier  # 1 email cocok 1 nasabah (simulasi)
    else:
        matched = None  # nol atau >1 cocok
    elapsed = time.time() - t0
    if elapsed < 0.25:
        time.sleep(0.25 - elapsed)
    if not matched:
        audit_svc.emit("TNT-TEST", corr, "SYSTEM", "identity-svc", "auth.identification_attempted",
                       "session", sess.channel_session_id, "identity-svc",
                       reason="no_unique_match", result="FAIL")
        return {"assurance_level": "AL0", "message": "kami tidak dapat mencocokkan data tersebut"}
    sess.assurance_level = "AL1"; sess.al_method = ["HANDLE_MATCH"]
    sess.al_established_at = now
    sess.al_expires_at = now + datetime.timedelta(seconds=TTL["AL1"])
    db.commit()
    audit_svc.emit("TNT-TEST", corr, "SYSTEM", "identity-svc", "auth.identification_attempted",
                   "session", sess.channel_session_id, "identity-svc", result="OK",
                   after={"al": "AL1"})
    return {"assurance_level": "AL1", "customer_id": matched}

def challenge(sess: ChannelSessionRow, purpose: str, corr: str, channel: str = "REGISTERED_EMAIL",
              simulate_delivery: bool = False, db: Session | None = None,
              tenant_id: str | None = None, recipient_email: str | None = None) -> dict:
    """FR-AUTH-003: AI tak pernah lihat kode; hanya hash SHA-256 disimpan di DB (otp_challenges).

    ``simulate_delivery`` is only passed by the development OTP simulator. The
    plain code is returned to that caller only; it is never written to the
    conversation transcript, audit record, or logs.
    """
    import os
    if _session_locked(sess):
        raise AppError("E_RATE_LIMIT", "locked", customer_message_id="AUTH.LOCKED")
    code = "123456" if os.getenv("TEST_MODE", "false").lower() in ("1", "true", "yes") else f"{secrets.randbelow(900000) + 100000}"
    code_hash = hashlib.sha256(code.encode()).hexdigest()
    cid = new_id("turn")
    now = _now()
    expires_at = now + datetime.timedelta(seconds=300)
    effective_tenant = tenant_id or "TNT-TEST"
    delivery_status = "SIMULATED" if simulate_delivery else "ISSUED"

    # Optional real SMTP delivery when recipient_email is supplied and not in simulation mode
    if recipient_email and not simulate_delivery and db is not None:
        try:
            from . import notification_service
            notif = notification_service.send_email_notification(
                db,
                tenant_id=effective_tenant,
                target_email=recipient_email,
                subject="[EAICS] Kode Verifikasi OTP Keamanan",
                body=(
                    f"Kode verifikasi OTP Anda adalah: {code}\n"
                    f"Berlaku selama 5 menit untuk tujuan: {purpose}.\n"
                    "Jangan pernah membagikan kode ini kepada siapa pun."
                ),
                idempotency_key=f"otp-{cid}",
            )
            delivery_status = notif.get("state", "FAILED")
        except Exception:
            delivery_status = "FAILED"

    if db is not None:
        from .models_a import OtpChallengeRow
        db.add(OtpChallengeRow(
            challenge_id=cid,
            tenant_id=effective_tenant,
            channel_session_id=sess.channel_session_id,
            purpose=purpose,
            code_hash=code_hash,
            delivery_channel=channel,
            delivery_status=delivery_status,
            attempts=0,
            status="PENDING",
            expires_at=expires_at,
            created_at=now,
        ))
        db.commit()
    else:
        _challenges[cid] = {"code_hash": code_hash, "exp": expires_at.timestamp(),
                            "sess": sess.channel_session_id, "purpose": purpose}
        _attempts[cid] = 0

    audit_svc.emit(effective_tenant, corr, "SYSTEM", "auth-svc", "auth.challenge_issued",
                   "challenge", cid, "auth-svc", session_id=sess.channel_session_id,
                   after={"durable": db is not None, "delivery_status": delivery_status})
    result = {"challenge_id": cid, "delivery_channel_masked": channel[:4] + "***",
              "expires_in": 300, "purpose": purpose, "durable": db is not None,
              "delivery_status": delivery_status,
              "assurance_target": "AL3" if purpose in ("HIGH_RISK", "T4", "AL3") else "AL2"}
    if simulate_delivery:
        result["simulated_delivery"] = True
        result["simulated_code"] = code
        result["simulation_notice"] = ("Simulator OTP pengembangan: kode ditampilkan di sini "
                                       "dan tidak pernah disimpan di transkrip.")
        audit_svc.emit(effective_tenant, corr, "SYSTEM", "auth-svc", "auth.challenge_simulated",
                       "challenge", cid, "auth-svc", session_id=sess.channel_session_id)
    return result

def verify(db: Session, sess: ChannelSessionRow, challenge_id: str, code: str, corr: str) -> dict:
    from .models_a import OtpChallengeRow

    now = _now()
    row = db.query(OtpChallengeRow).filter_by(challenge_id=challenge_id).first()
    if row is not None:
        if row.channel_session_id != sess.channel_session_id or row.status != "PENDING":
            raise AppError("E_NOT_FOUND", "challenge not found", customer_message_id="AUTH.CHALLENGE_INVALID")
        exp = row.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=datetime.timezone.utc)
        if now > exp:
            row.status = "EXPIRED"
            db.commit()
            raise AppError("E_VALIDATION", "code expired, new challenge issued", customer_message_id="AUTH.CODE_EXPIRED")
        if _session_locked(sess):
            raise AppError("E_RATE_LIMIT", "locked", customer_message_id="AUTH.LOCKED")
        ok = hashlib.sha256(code.encode()).hexdigest() == row.code_hash
        if ok:
            is_stepup = row.purpose in ("HIGH_RISK", "T4", "AL3")
            sess.assurance_level = "AL3" if is_stepup else "AL2"
            sess.al_method = ["OTP", "KNOWLEDGE_SUPPLEMENT"] if is_stepup else ["OTP"]
            sess.al_established_at = now
            sess.al_expires_at = now + datetime.timedelta(seconds=TTL[sess.assurance_level])
            sess.auth_failed_count = 0
            row.status = "VERIFIED"
            row.used_at = now
            db.commit()
            audit_svc.emit(row.tenant_id or "TNT-TEST", corr, "SYSTEM", "auth-svc", "auth.challenge_verified",
                           "challenge", challenge_id, "auth-svc", session_id=sess.channel_session_id,
                           after={"al": sess.assurance_level, "durable": True})
            expires = sess.al_expires_at.isoformat() if sess.al_expires_at else None
            return {"verified": True, "assurance_level": sess.assurance_level,
                    "attempts_remaining": MAX_ATTEMPTS, "expires_at": expires,
                    "idle_ttl_seconds": TTL.get(sess.assurance_level), "durable": True}
        row.attempts = (row.attempts or 0) + 1
        sess.auth_failed_count += 1
        left = MAX_ATTEMPTS - row.attempts
        if left <= 0:
            locked_until = now + datetime.timedelta(seconds=LOCK_S)
            sess.lock_state = "LOCKED"
            sess.locked_until = locked_until
            row.status = "LOCKED"
            _unlock[sess.channel_session_id] = locked_until.timestamp()
            db.commit()
            audit_svc.emit(row.tenant_id or "TNT-TEST", corr, "SYSTEM", "auth-svc", "auth.locked_out",
                           "session", sess.channel_session_id, "auth-svc", session_id=sess.channel_session_id)
            raise AppError("E_RATE_LIMIT", "locked after 3 fails, routed to human",
                           customer_message_id="AUTH.LOCKED")
        db.commit()
        audit_svc.emit(row.tenant_id or "TNT-TEST", corr, "SYSTEM", "auth-svc", "auth.challenge_failed",
                       "challenge", challenge_id, "auth-svc", result="FAIL")
        return {"verified": False, "assurance_level": sess.assurance_level,
                "attempts_remaining": left, "durable": True}

    # Legacy in-memory fallback (only if challenge() was invoked without db)
    ch = _challenges.get(challenge_id)
    if not ch or ch["sess"] != sess.channel_session_id:
        raise AppError("E_NOT_FOUND", "challenge not found", customer_message_id="AUTH.CHALLENGE_INVALID")
    if time.time() > ch["exp"]:
        raise AppError("E_VALIDATION", "code expired, new challenge issued", customer_message_id="AUTH.CODE_EXPIRED")
    if _session_locked(sess):
        raise AppError("E_RATE_LIMIT", "locked", customer_message_id="AUTH.LOCKED")
    ok = hashlib.sha256(code.encode()).hexdigest() == ch["code_hash"]
    if ok:
        is_stepup = ch["purpose"] in ("HIGH_RISK", "T4", "AL3")
        sess.assurance_level = "AL3" if is_stepup else "AL2"
        sess.al_method = ["OTP", "KNOWLEDGE_SUPPLEMENT"] if is_stepup else ["OTP"]
        sess.al_established_at = now
        sess.al_expires_at = now + datetime.timedelta(seconds=TTL[sess.assurance_level])
        sess.auth_failed_count = 0
        db.commit()
        _challenges.pop(challenge_id, None)
        audit_svc.emit("TNT-TEST", corr, "SYSTEM", "auth-svc", "auth.challenge_verified",
                       "challenge", challenge_id, "auth-svc", session_id=sess.channel_session_id,
                       after={"al": sess.assurance_level})
        expires = sess.al_expires_at.isoformat() if sess.al_expires_at else None
        return {"verified": True, "assurance_level": sess.assurance_level,
                "attempts_remaining": MAX_ATTEMPTS, "expires_at": expires,
                "idle_ttl_seconds": TTL.get(sess.assurance_level)}
    _attempts[challenge_id] = _attempts.get(challenge_id, 0) + 1
    sess.auth_failed_count += 1; db.commit()
    left = MAX_ATTEMPTS - _attempts[challenge_id]
    audit_svc.emit("TNT-TEST", corr, "SYSTEM", "auth-svc", "auth.challenge_failed",
                   "challenge", challenge_id, "auth-svc", result="FAIL")
    if left <= 0:
        locked_until = _now() + datetime.timedelta(seconds=LOCK_S)
        sess.lock_state = "LOCKED"
        sess.locked_until = locked_until
        _unlock[sess.channel_session_id] = locked_until.timestamp()
        db.commit()
        audit_svc.emit("TNT-TEST", corr, "SYSTEM", "auth-svc", "auth.locked_out",
                       "session", sess.channel_session_id, "auth-svc", session_id=sess.channel_session_id)
        raise AppError("E_RATE_LIMIT", "locked after 3 fails, routed to human",
                       customer_message_id="AUTH.LOCKED")
    return {"verified": False, "assurance_level": sess.assurance_level, "attempts_remaining": left}

def check_session(sess: ChannelSessionRow) -> str:
    """FR-AUTH-006: kedaluwarsa -> turun ke AL0, konteks percakapan dipertahankan."""
    if sess.al_expires_at and _now() > sess.al_expires_at.replace(tzinfo=datetime.timezone.utc):
        sess.assurance_level = "AL0"
        return "AL0"
    return sess.assurance_level

def record_consent(customer_id: str | None, conv_id: str, purpose: str, granted: bool,
                   version: str, corr: str, al: str = "AL1", db: Session | None = None,
                   tenant_id: str | None = None) -> dict:
    c = {"consent_id": new_id("turn"), "customer_id": customer_id, "conversation_id": conv_id,
         "purpose": purpose, "text_version": version, "granted": granted,
         "granted_at": _now().isoformat(), "assurance_level": al}
    _consents.append(c)
    if db is not None:
        from .models_a import ConsentRow
        db.add(ConsentRow(consent_id=c["consent_id"], tenant_id=tenant_id or "TNT-TEST",
                          customer_id=customer_id, conversation_id=conv_id, purpose=purpose,
                          text_version=version, granted=bool(granted), assurance_level=al,
                          granted_at=_now()))
        db.commit()
    audit_svc.emit(tenant_id or "TNT-TEST", corr, "CUSTOMER", customer_id or "anon",
                   "consent.granted" if granted else "consent.refused",
                   "consent", c["consent_id"], "auth-svc", conversation_id=conv_id,
                   after={"purpose": purpose, "text_version": version})
    return c


def has_consent(db: Session | None, conv_id: str, purpose: str) -> bool:
    """True only when the latest consent for this purpose is granted."""
    row = None
    if db is not None:
        from .models_a import ConsentRow
        row = (db.query(ConsentRow)
               .filter_by(conversation_id=conv_id, purpose=purpose)
               .order_by(ConsentRow.granted_at.desc()).first())
    if row is not None:
        return bool(row.granted)
    for c in reversed(_consents):
        if c["conversation_id"] == conv_id and c["purpose"] == purpose:
            return bool(c["granted"])
    return False

def qa_consented(conv_id: str, db: Session | None = None) -> bool:
    if db is not None:
        from .models_a import ConsentRow
        row = (db.query(ConsentRow)
               .filter_by(conversation_id=conv_id, purpose="QA_REVIEW")
               .order_by(ConsentRow.granted_at.desc()).first())
        if row is not None:
            return bool(row.granted)
    for c in reversed(_consents):
        if c["conversation_id"] == conv_id and c["purpose"] == "QA_REVIEW":
            return bool(c["granted"])
    return True


def list_consents(db: Session, conv_id: str, tenant_id: str) -> list[dict]:
    from .models_a import ConsentRow
    rows = (db.query(ConsentRow)
            .filter_by(conversation_id=conv_id, tenant_id=tenant_id)
            .order_by(ConsentRow.granted_at.desc()).all())
    return [
        {
            "consent_id": r.consent_id,
            "customer_id": r.customer_id,
            "conversation_id": r.conversation_id,
            "purpose": r.purpose,
            "text_version": r.text_version,
            "granted": bool(r.granted),
            "assurance_level": r.assurance_level,
            "granted_at": r.granted_at.isoformat() if r.granted_at else None,
        }
        for r in rows
    ]
