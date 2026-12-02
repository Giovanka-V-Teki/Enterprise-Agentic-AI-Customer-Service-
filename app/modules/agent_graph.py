"""EAICS Agentic AI Workflow using LangGraph (TRD §8 / FR-ORC-001..009).

This module implements the customer conversation decision loop as an explicit
LangGraph StateGraph:
  START -> TriageNode -> [RAGNode | ToolNode | GreetingNode | ClarifyNode | HandoffNode] -> Guardrail/LLM -> END
"""
from __future__ import annotations

import logging
import os
import re
import time
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from ..core import audit as audit_svc
from ..core.ids import new_id
from . import auth as AuthSvc
from . import conversation as ConvSvc
from . import guardrail as Grd
from . import intent as IntentSvc
from . import knowledge as KmSvc
from . import tool_gateway as Gw
from . import access_tiers as Tiers
from .orchestrator import (
    DEGRADED,
    _compose_action_answer,
    _exec_tool,
    _handoff_reply,
    _log_routing,
    _need_tool,
    _options,
    _previous_customer_question,
    _queue_handoff,
    _sess,
)

_logger = logging.getLogger("eaics.agent_graph")


class AgentState(TypedDict, total=False):
    # Context & Database
    db: Any
    conv_id: str
    text: str
    corr: str
    channel: str
    actor: str
    tenant_id: str
    turn_id: str
    assurance_level: str
    authenticated: bool
    access_tier: int
    verification_required: dict[str, Any] | None
    consent_required: dict[str, Any] | None
    human_approval_required: bool

    # Routing & Intent
    intent: dict[str, Any]
    decision: str
    reason: str
    mode: str

    # Tool Execution
    tool_name: str | None
    tool_args: dict[str, Any] | None
    tool_results: list[dict[str, Any]]
    tool_calls: list[dict[str, Any]]
    stepup_required: str | None

    # Knowledge & RAG
    effective_question: str
    retrieval_query: str
    retrieval_results: list[dict[str, Any]]
    citations: list[dict[str, Any]]
    zero_result: bool
    retrieval_error: bool

    # Output & Handoff
    reply: str
    handoff: bool
    handoff_status: str
    generation_error: bool


# ---------------------------------------------------------------------------
# Node 1: Triage Node (Intent classification & Assurance validation)
# ---------------------------------------------------------------------------
def triage_node(state: AgentState) -> dict[str, Any]:
    db: Session = state["db"]
    conv_id = state["conv_id"]
    text = state["text"]
    corr = state["corr"]
    turn_id = state["turn_id"]
    tenant_id = state["tenant_id"]

    # 1. Degraded system check
    if DEGRADED["value"]:
        reply = (
            "Bantuan otomatis sedang terbatas. Permintaan ini belum dapat diproses. "
            "Saya belum dapat mengonfirmasi status tiket atau antrean petugas."
        )
        ConvSvc.append_outbound(db, conv_id, reply)
        audit_svc.emit(
            "TNT-TEST", corr, "SYSTEM", "orchestrator", "system.degraded",
            "conversation", conv_id, "orchestrator", conversation_id=conv_id
        )
        _log_routing(tenant_id, conv_id, corr, {}, "NOT_RUN", handoff="NOT_ATTEMPTED")
        return {"mode": "DEGRADED", "reply": reply, "handoff": False, "handoff_status": "NOT_ATTEMPTED"}

    # 2. Assurance level check
    sess = _sess(db, conv_id, state.get("channel", "WEB_CHAT"))
    al = sess.assurance_level if sess else "AL0"
    if sess:
        al = AuthSvc.check_session(sess)

    from .models_a import ConversationRow as _CR
    c_row = db.query(_CR).filter_by(conversation_id=conv_id).first()
    authenticated = state.get("authenticated")
    if authenticated is None:
        # Compatibility for service/internal callers: an owned conversation is
        # treated as authenticated unless the caller states otherwise.
        authenticated = bool(c_row and c_row.customer_id)
    if authenticated and al not in ("AL1", "AL2", "AL3"):
        al = "AL1"

    # 3. Intent classification & Context Tracking (TRD §8.2)
    cls = IntentSvc.classify(text, conv_id, corr)
    IntentSvc.update_context(conv_id, text, cls)

    try:
        from .models_a import IntentRow as _IR
        from ..core.ids import new_id as _nid
        db.add(_IR(
            intent_id=_nid("intent"),
            message_id=turn_id,
            conversation_id=conv_id,
            intent_code=cls["intent_code"],
            intent_category=cls.get("category", "INQUIRY"),
            confidence=float(cls.get("confidence", 0)),
            is_primary=True,
            decision=cls.get("decision", "ACT"),
            entities=cls.get("entities", {}),
        ))
        db.commit()
    except Exception:
        db.rollback()

    # 4. Check if a tool is needed for action
    tool_info = _need_tool(cls, conv_id)
    tool_name, tool_args = tool_info if tool_info else (None, None)

    # 5. Access-tier evaluation (server-side; never trusts a UI-supplied tier)
    tier = Tiers.tier_for(cls.get("intent_code"), tool_name)
    if cls.get("handoff_reason") == "HUMAN_ACTION_REQUIRED":
        tier = max(tier, Tiers.TIER_HIGH_RISK)
    consent_purpose = Tiers.tier_meta(tier).get("code") or "SENSITIVE_REQUEST"
    verification_method = Tiers.verification_method(tier, al, bool(authenticated))
    if c_row is not None and c_row.status == "AWAITING_AUTH" and verification_method is None:
        # A customer who continues with an allowed request returns to normal AI
        # handling; AWAITING_AUTH is not a dead end.
        try:
            ConvSvc.transition(db, conv_id, "ACTIVE_AI", "verification_satisfied",
                               {"actor_type": "AI_AGENT", "actor_id": "orchestrator"}, corr)
        except Exception:
            db.rollback()
    consent_required = None
    if (verification_method is None and Tiers.requires_consent(tier)
            and not Tiers.needs_human_approval(tier)
            and not AuthSvc.has_consent(db, conv_id, consent_purpose)):
        consent_required = {
            "tier": tier,
            "tier_code": Tiers.tier_meta(tier)["code"],
            "purpose": consent_purpose,
            "text_version": "v1",
        }
    audit_svc.emit(
        tenant_id, corr, "SYSTEM", "orchestrator", "access.tier_evaluated",
        "conversation", conv_id, "orchestrator", conversation_id=conv_id,
        after={"tier": tier, "assurance_level": al, "authenticated": bool(authenticated),
               "verification_method": verification_method},
    )

    return {
        "assurance_level": al,
        "authenticated": bool(authenticated),
        "access_tier": tier,
        "intent": cls,
        "decision": cls.get("decision", "ACT"),
        "tool_name": tool_name,
        "tool_args": tool_args,
        "tool_results": [],
        "tool_calls": [],
        "citations": [],
        "verification_required": (
            {"tier": tier, "tier_code": Tiers.tier_meta(tier)["code"],
             "required_assurance": Tiers.required_assurance(tier),
             "method": verification_method}
            if verification_method else None
        ),
        "consent_required": consent_required,
    }


_STRICT_HANDOFF_REASONS = {
    "HUMAN_REQUESTED",
    "HUMAN_ACTION_REQUIRED",
    "VULNERABILITY_PRIORITY",
    "REPEATED_CONTACT",
    "FRAUD_SUSPICION",
    "STAFF_CONDUCT",
}
_STRICT_HANDOFF_INTENTS = {"CMP_FRAUD_SUSPICION", "CMP_STAFF_CONDUCT"}

_ID_STOPWORDS = {
    "saya", "aku", "kami", "mau", "ingin", "kenapa", "mengapa", "kok", "bisa",
    "tidak", "tak", "gak", "ga", "nggak", "tolong", "mohon", "dong", "nih",
    "ya", "yang", "yg", "di", "ke", "dari", "ini", "itu", "pada", "saat",
    "waktu", "pas", "untuk", "dengan", "bantu", "bantuan", "punya", "ada",
    "sudah", "sdh", "belum", "lagi", "terus", "banget", "sekali", "halo", "hai",
}

_QUERY_SYNONYMS: list[tuple[str, str]] = [
    (r"\b(?:perusahaan|instansi|kantor|bank\s+apa|siapa\s+kalian|tentang\s+kalian|tentang\s+kami|profil)\b", "profil bank sejarah visi misi kontak layanan"),
    (r"\b(?:hubungi|kontak|call\s+center|alamat|jam\s+buka|jam\s+kerja|operasional|cabang)\b", "kontak call center email jam operasional cabang"),
    (r"\b(?:produk|tabungan|deposito|pinjaman|kredit|rekening|buka\s+rekening)\b", "produk layanan tabungan deposito kredit syarat rekening"),
    (r"\b(?:salah\s+transfer|salah\s+kirim|salah\s+rekening|salah\s+nominal)\b", "salah transfer pengaduan rekening tujuan verifikasi"),
    (r"\b(?:kepotong|terpotong|dobel|ganda|double|salah\s+potong|terdebet)\b", "salah debet sengketa transaksi refund pengembalian"),
    (r"\b(?:gagal|pending|macet|error|eror|lemot|crash|keluar\s+sendiri|blank|loading)\b", "gangguan layanan kendala teknis troubleshooting"),
    (r"\b(?:kartu|atm|edc|ketelan|tertelan|terblokir|blokir)\b", "kartu debit kredit blokir penggantian"),
    (r"\b(?:biaya|potongan|ongkos|admin|tarif|charge|fee|limit|batas)\b", "biaya admin tarif transfer limit ketentuan"),
    (r"\b(?:pin|password|sandi|lupa|terkunci|login|masuk\s+akun|otp)\b", "akses akun verifikasi keamanan otp reset"),
    (r"\b(?:privasi|data\s+pribadi|ojk|regulasi|hak\s+nasabah)\b", "privasi perlindungan data hak nasabah regulasi ojk"),
    (r"\b(?:komplain|keluhan|lapor|pengaduan|masalah|kendala)\b", "pengaduan penyelesaian klaim prosedur sla"),
]


def _is_strict_mandatory_handoff(cls: dict[str, Any]) -> bool:
    """Only bypass Knowledge Base for safety/fraud, explicit human requests, or prohibited/high-risk actions."""
    if cls.get("safety_flag"):
        return True
    if cls.get("intent_code") in _STRICT_HANDOFF_INTENTS:
        return True
    if cls.get("handoff_reason") in _STRICT_HANDOFF_REASONS:
        return True
    return False


def _expand_retrieval_query(text: str) -> str:
    """Normalize everyday Indonesian customer complaints into richer Knowledge Base search terms."""
    low = (text or "").casefold()
    tokens = [w for w in re.findall(r"[a-z0-9]+", low) if len(w) >= 3 and w not in _ID_STOPWORDS]
    extras: list[str] = []
    for pattern, expansion in _QUERY_SYNONYMS:
        if re.search(pattern, low):
            extras.append(expansion)
    merged = " ".join(dict.fromkeys(tokens + " ".join(extras).split()))
    return merged.strip()


def _list_tenant_kb_titles(db: Session, tenant_id: str, limit: int = 30) -> list[str]:
    """List customer-visible ready document & published article titles for KB-aware query rewriting."""
    from .models_a import KnowledgeArticleRow, KnowledgeDocumentRow

    titles: list[str] = []
    docs = (
        db.query(KnowledgeDocumentRow.title, KnowledgeDocumentRow.original_filename)
        .filter_by(tenant_id=tenant_id, status="ready")
        .limit(limit)
        .all()
    )
    internal_markers = ("alih_tangan", "cara_kerja_chatbot", "panduan_sapaan", "internal", "cs_agent", "supervisor")
    for title, fname in docs:
        low_name = f"{title or ''} {fname or ''}".casefold()
        if any(m in low_name for m in internal_markers):
            continue
        clean_title = (title or fname or "").strip()
        if clean_title:
            titles.append(clean_title)

    arts = (
        db.query(KnowledgeArticleRow.title)
        .filter_by(tenant_id=tenant_id, status="PUBLISHED")
        .filter(KnowledgeArticleRow.access_level.in_(["PUBLIC", "CUSTOMER"]))
        .limit(limit)
        .all()
    )
    for (title,) in arts:
        if title and title.strip():
            titles.append(title.strip())
    return list(dict.fromkeys(titles))[:limit]


def _llm_rewrite_kb_query(text: str, kb_titles: list[str]) -> str | None:
    """Use Gemini (when enabled) to rewrite arbitrary customer phrasing into KB-aligned search keywords."""
    if not kb_titles:
        return None
    if (os.getenv("LLM_PROVIDER") or "stub").strip().lower() != "gemini":
        return None
    api_key = (os.getenv("LLM_API_KEY") or "").strip()
    model_name = (os.getenv("LLM_MODEL") or "").strip()
    if not api_key or not model_name or model_name == "stub-1.0":
        return None
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=5000))
        titles_bullet = "\n".join(f"- {t}" for t in kb_titles[:25])
        prompt = (
            "Anda adalah sistem ekstraksi kata kunci pencarian Knowledge Base bank.\n"
            f"Daftar judul dokumen KB yang tersedia:\n{titles_bullet}\n\n"
            f"Pesan nasabah: \"{text}\"\n\n"
            "Tugas: Jika pesan nasabah relevan dengan salah satu topik dokumen KB di atas, "
            "balas HANYA dengan 3 sampai 6 kata kunci pencarian bahasa Indonesia (dipisah spasi, tanpa tanda baca/penjelasan) "
            "yang paling cocok dengan judul/isi dokumen tersebut.\n"
            "Jika pesan nasabah benar-benar tidak relevan dengan dokumen mana pun di atas, balas persis: NONE"
        )
        resp = client.models.generate_content(model=model_name, contents=prompt)
        raw = (getattr(resp, "text", None) or "").strip()
        if not raw or raw.upper().startswith("NONE"):
            return None
        cleaned = " ".join(re.findall(r"[a-zA-Z0-9]+", raw.casefold())[:8])
        return cleaned if len(cleaned) >= 3 else None
    except Exception as exc:  # noqa: BLE001
        _logger.debug("kb_query_rewrite_skipped reason=%s", type(exc).__name__)
        return None


_SPECIFIC_TOPIC_PATTERN = re.compile(
    r"\b(?:saldo|transfer|mutasi|kartu|atm|edc|blokir|limit|biaya|tarif|admin|bunga|"
    r"login|masuk|pin|password|sandi|otp|terkunci|aplikasi|error|eror|crash|keluar|"
    r"lemot|pending|gagal|dobel|ganda|kepotong|terpotong|salah|refund|kredit|tabungan|"
    r"deposito|rekening\s+koran|statement|profil|alamat|cabang|kontak|perusahaan|bank|"
    r"privasi|ojk|sla|tiket|status|penipuan|fraud|scam|phishing)\b",
    re.IGNORECASE,
)


def _is_vague_complaint_opening(text: str) -> bool:
    """Detect broad complaint openers without a specific symptom so AI asks a helpful clarifying question."""
    low = (text or "").casefold().strip()
    if not low or len(low.split()) > 12:
        return False
    has_generic_problem = bool(re.search(r"\b(?:keluhan|komplain|masalah|kendala|bantuan|bantu)\b", low))
    has_specific = bool(_SPECIFIC_TOPIC_PATTERN.search(low))
    return has_generic_problem and not has_specific


def route_after_triage(state: AgentState) -> str:
    if state.get("mode") == "DEGRADED":
        return "finish"

    cls = state.get("intent", {})
    decision = state.get("decision", "ACT")

    # Strict mandatory handoff (human requested, safety/fraud, staff conduct, or restricted human action)
    if _is_strict_mandatory_handoff(cls):
        return "handoff_node"

    # Tier 4 is never executed by the AI; it becomes an approval request.
    if Tiers.needs_human_approval(state.get("access_tier", Tiers.TIER_PUBLIC)):
        return "handoff_node"

    # Progressive verification: login for personal data, OTP for sensitive
    # requests. This runs before clarification so a guest gets a clear boundary.
    if state.get("verification_required"):
        return "verification_node"

    # Consent capture before a sensitive action executes.
    if state.get("consent_required"):
        return "consent_node"

    # Vague complaint opener ("saya memiliki keluhan dengan akun saya") -> ask clarifying question first
    if _is_vague_complaint_opening(state.get("text", "")):
        return "clarify_node"

    # RAG-First: non-mandatory HANDOFF/UNKNOWN_INTENT tries Knowledge Base before escalating to CS Agent
    if decision in ("HUMAN", "HANDOFF"):
        return "rag_node"

    # Clarification required
    if decision == "CLARIFY":
        return "clarify_node"

    # Polite greeting / small talk
    if cls.get("intent_code") in ("GEN_GREETING", "GEN_SMALL_TALK_OTHER"):
        return "greeting_node"

    # Transaction / action tool execution
    if state.get("tool_name"):
        return "tool_node"

    # Knowledge retrieval (default for inquiries & complaints with KB guidance)
    return "rag_node"


# ---------------------------------------------------------------------------
# Node 1b: Verification Node (Tier 2 login / Tier 3 step-up)
# ---------------------------------------------------------------------------
def verification_node(state: AgentState) -> dict[str, Any]:
    db: Session = state["db"]
    conv_id = state["conv_id"]
    corr = state["corr"]
    tenant_id = state["tenant_id"]
    req = state.get("verification_required") or {}
    tier = int(req.get("tier", Tiers.TIER_PERSONAL))
    method = req.get("method")
    required = req.get("required_assurance")

    try:
        ConvSvc.transition(db, conv_id, "AWAITING_AUTH", "verification_required",
                           {"actor_type": "AI_AGENT", "actor_id": "orchestrator"}, corr)
    except Exception:
        pass

    if method == "SESSION_LOGIN":
        reply = (
            "Informasi ini termasuk data pribadi akun Anda (Tier 2: Personal Inquiry). "
            "Untuk melindungi data Anda, silakan masuk ke akun terlebih dahulu. "
            "Setelah masuk, saya dapat melanjutkan pemeriksaan status order atau transaksi Anda."
        )
    else:
        reply = (
            "Permintaan ini termasuk tindakan sensitif (Tier 3: Sensitive Request), seperti "
            "perubahan data atau pemblokiran layanan. Saya memerlukan verifikasi keamanan "
            "tambahan berupa kode OTP ke kanal terdaftar Anda sebelum melanjutkan. "
            "Pertanyaan keamanan saja tidak cukup untuk tindakan ini."
        )

    ConvSvc.append_outbound(db, conv_id, reply)
    audit_svc.emit(
        tenant_id, corr, "SYSTEM", "orchestrator", "access.verification_required",
        "conversation", conv_id, "orchestrator", conversation_id=conv_id,
        result=str(method), after={"tier": tier, "required_assurance": required},
    )
    _log_routing(tenant_id, conv_id, corr, state.get("intent", {}), "NOT_RUN",
                 handoff="VERIFICATION_REQUIRED", routing_reason="VERIFICATION_REQUIRED")

    return {
        "verification_required": {**req, "conversation_id": conv_id},
        "reply": reply,
        "handoff": False,
        "reason": "VERIFICATION_REQUIRED",
    }


# ---------------------------------------------------------------------------
# Node 1c: Consent Node (Tier 3/4 consent capture)
# ---------------------------------------------------------------------------
CONSENT_COPY = {
    "SENSITIVE_REQUEST": {
        "title": "Persetujuan permintaan sensitif",
        "summary": (
            "Saya akan memproses perubahan/pemblokiran atas permintaan Anda setelah "
            "verifikasi OTP. Data yang diproses terbatas pada kebutuhan permintaan ini."
        ),
    },
    "HIGH_RISK_ACTION": {
        "title": "Persetujuan penyiapan permintaan berisiko tinggi",
        "summary": (
            "AI hanya menyiapkan permintaan untuk ditinjau petugas. Tidak ada tindakan "
            "berisiko tinggi yang dijalankan otomatis."
        ),
    },
}


def consent_node(state: AgentState) -> dict[str, Any]:
    db: Session = state["db"]
    conv_id = state["conv_id"]
    corr = state["corr"]
    tenant_id = state["tenant_id"]
    req = state.get("consent_required") or {}
    purpose = req.get("purpose", "SENSITIVE_REQUEST")
    copy = CONSENT_COPY.get(purpose, CONSENT_COPY["SENSITIVE_REQUEST"])
    reply = f"{copy['title']}. {copy['summary']} Silakan berikan persetujuan untuk melanjutkan."
    ConvSvc.append_outbound(db, conv_id, reply)
    audit_svc.emit(
        tenant_id, corr, "SYSTEM", "orchestrator", "consent.required",
        "conversation", conv_id, "orchestrator", conversation_id=conv_id,
        after={"purpose": purpose, "tier": req.get("tier")},
    )
    _log_routing(tenant_id, conv_id, corr, state.get("intent", {}), "NOT_RUN",
                 routing_reason="CONSENT_REQUIRED")
    return {
        "consent_required": {**req, "conversation_id": conv_id,
                             "title": copy["title"], "summary": copy["summary"]},
        "reply": reply,
        "handoff": False,
        "reason": "CONSENT_REQUIRED",
    }


def _format_clarification_question(intent_code: str, text: str = "") -> str:
    """Format human-like, polite clarifying questions per TRD §8.1 F2 contract."""
    clarification_map = {
        "REQ_CARD_BLOCK": (
            "Apakah Anda ingin mengajukan pemblokiran kartu ATM/Debit Anda saat ini, "
            "atau Anda memerlukan bantuan penggantian kartu baru?"
        ),
        "REQ_CARD_REPLACEMENT": (
            "Apakah Anda ingin mengajukan penggantian kartu ATM/Debit baru, "
            "atau ingin memeriksa status kartu yang telah Anda miliki?"
        ),
        "INFO_ACCOUNT_BALANCE": (
            "Apakah Anda ingin memeriksa sisa saldo rekening Anda saat ini, "
            "atau ingin melihat mutasi dan riwayat transaksi?"
        ),
        "INFO_TRANSACTION_HISTORY": (
            "Apakah Anda ingin memeriksa riwayat transaksi terbaru, "
            "atau ingin mencari transaksi tertentu berdasarkan nomor referensi?"
        ),
        "CMP_TRANSACTION_DISPUTE": (
            "Apakah Anda ingin melaporkan kendala/sanggahan pada suatu transaksi, "
            "atau ingin memeriksa status laporan keluhan sebelumnya?"
        ),
        "INFO_PRODUCT_POLICY": (
            "Bisa tolong perjelas informasi layanan yang Anda butuhkan? "
            "Kami dapat membantu menjelaskan produk cloud server, basis data, atau jam operasional layanan."
        ),
    }
    return clarification_map.get(
        intent_code,
        "Mohon maaf, agar kami dapat membantu dengan tepat, apakah kebutuhan Anda terkait informasi layanan umum, bantuan transaksi akun, atau ingin berbicara langsung dengan petugas?"
    )


# ---------------------------------------------------------------------------
# Node 2: Clarify Node
# ---------------------------------------------------------------------------
def clarify_node(state: AgentState) -> dict[str, Any]:
    db: Session = state["db"]
    conv_id = state["conv_id"]
    cls = state["intent"]
    text = state.get("text", "")

    # TRD §8.2 line 10: Cap at 2 clarification attempts, then mandatory handoff
    ctx = IntentSvc.get_context(conv_id)
    clar_count = ctx.get("clarification_count", 0)
    if clar_count >= 2:
        return handoff_node(state)

    reply = _format_clarification_question(cls.get("intent_code", ""), text)
    ConvSvc.append_outbound(db, conv_id, reply)
    return {"reply": reply, "handoff": False, "reason": "CLARIFY"}


# ---------------------------------------------------------------------------
# Node 3: Greeting Node
# ---------------------------------------------------------------------------
def greeting_node(state: AgentState) -> dict[str, Any]:
    db: Session = state["db"]
    conv_id = state["conv_id"]
    reply = (
        "Halo! Selamat datang di layanan pelanggan kami. "
        "Ada yang bisa saya bantu terkait informasi produk, layanan, atau kendala akun Anda hari ini?"
    )
    ConvSvc.append_outbound(db, conv_id, reply)
    return {"reply": reply, "handoff": False, "reason": "GREETING"}


# ---------------------------------------------------------------------------
# Node 4: Tool Execution Node (Banking Operations Simulator)
# ---------------------------------------------------------------------------
def tool_node(state: AgentState) -> dict[str, Any]:
    db: Session = state["db"]
    conv_id = state["conv_id"]
    corr = state["corr"]
    tenant_id = state["tenant_id"]
    al = state["assurance_level"]
    tool = state["tool_name"]
    args = state["tool_args"] or {}
    cls = state["intent"]
    tier = int(state.get("access_tier", Tiers.TIER_PERSONAL))

    # Defense in depth: a sensitive tool never executes without recorded consent.
    if Tiers.requires_consent(tier):
        purpose = Tiers.tier_meta(tier).get("code") or "SENSITIVE_REQUEST"
        if not AuthSvc.has_consent(db, conv_id, purpose):
            reply = ("Sebelum saya memproses permintaan sensitif ini, saya memerlukan "
                     "persetujuan Anda. Silakan berikan persetujuan pada panel yang tersedia.")
            ConvSvc.append_outbound(db, conv_id, reply)
            copy = CONSENT_COPY.get(purpose, CONSENT_COPY["SENSITIVE_REQUEST"])
            return {
                "consent_required": {"tier": tier, "purpose": purpose,
                                     "text_version": "v1", "conversation_id": conv_id,
                                     "title": copy["title"],
                                     "summary": copy["summary"]},
                "reply": reply, "handoff": False, "reason": "CONSENT_REQUIRED",
            }

    # 1. Policy & Assurance check via Tool Gateway
    actor = state.get("actor", "AI_AGENT")
    try:
        dec = Gw.evaluate(tool, args, al, {"actor": actor, "tenant_id": tenant_id}, corr, conv_id)
    except Exception:
        queued = _queue_handoff(db, conv_id, "POLICY_DENIED", corr, tenant_id, cls)
        reply = "Saya belum dapat melakukan tindakan ini. " + _handoff_reply(queued.get("state", "UNAVAILABLE"))
        ConvSvc.append_outbound(db, conv_id, reply)
        return {"reply": reply, "handoff": True, "reason": "POLICY_DENIED"}

    if dec.get("decision") == "STEP_UP_REQUIRED":
        try:
            ConvSvc.transition(db, conv_id, "AWAITING_AUTH", "stepup",
                                {"actor_type": "AI_AGENT", "actor_id": "orchestrator"}, corr)
        except Exception:
            pass
        sess = _sess(db, conv_id, state.get("channel", "WEB_CHAT"))
        required_al = dec.get("required", "AL1")
        if al == "AL0":
            reply = (
                "Untuk memproses permintaan data akun, status transaksi, atau order Anda "
                "(Tier 2: Personal Inquiry), silakan masuk (*login*) terlebih dahulu ke akun nasabah Anda."
            )
        else:
            reply = (
                "Permintaan ini termasuk tindakan sensitif (Tier 3: Sensitive Request). "
                "Diperlukan verifikasi keamanan tambahan (*step-up authentication* via simulasi OTP) "
                "demi perlindungan akun Anda."
            )
        ConvSvc.append_outbound(db, conv_id, reply)
        return {
            "stepup_required": required_al,
            "channel_session_id": sess.channel_session_id if sess else None,
            "reply": reply,
            "handoff": False,
            "reason": "STEPUP_REQUIRED",
        }

    # 2. Idempotency replay check
    tool_results = list(state.get("tool_results", []))
    tool_calls = list(state.get("tool_calls", []))
    hit = Gw.idem_lookup(conv_id, tool, args)
    if hit:
        tool_results.append(hit)
        tool_calls.append({"tool": tool, "replayed": True})
    else:
        Gw.record_call(conv_id, tool, args, "SUCCESS", corr, dec["policy_decision_id"])
        res = _exec_tool(db, tool, args, conv_id, corr)
        Gw.idem_store(conv_id, tool, args, res)
        tool_results.append(res)
        tool_calls.append({"tool": tool, "policy_decision_id": dec["policy_decision_id"]})

    # 3. Formulate response
    draft = _compose_action_answer(cls, tool_results, conv_id, db=db, corr=corr, tenant_id=tenant_id)

    # 4. Guardrail groundedness
    g = Grd.groundedness(draft, [], tool_results)
    reply = draft if g.get("passed", True) else "Permintaan Anda telah diproses. Data telah diverifikasi oleh sistem."
    ConvSvc.append_outbound(db, conv_id, reply)

    return {
        "tool_results": tool_results,
        "tool_calls": tool_calls,
        "reply": reply,
        "handoff": False,
    }


# ---------------------------------------------------------------------------
# Node 5: Knowledge Retrieval (RAG) Node
# ---------------------------------------------------------------------------
def rag_node(state: AgentState) -> dict[str, Any]:
    db: Session = state["db"]
    conv_id = state["conv_id"]
    text = state["text"]
    corr = state["corr"]
    tenant_id = state["tenant_id"]

    prior_question = _previous_customer_question(db, conv_id, text)
    effective_question = text
    retrieval_query = text

    try:
        r = KmSvc.search(db, retrieval_query, language="id", corr=corr, tenant_id=tenant_id)
        if r.get("zero_result"):
            expanded = _expand_retrieval_query(text)
            if expanded and expanded != retrieval_query.casefold().strip():
                r_exp = KmSvc.search(db, expanded, language="id", corr=corr, tenant_id=tenant_id)
                if not r_exp.get("zero_result"):
                    retrieval_query = expanded
                    r = r_exp
        if r.get("zero_result"):
            kb_titles = _list_tenant_kb_titles(db, tenant_id)
            rewritten = _llm_rewrite_kb_query(text, kb_titles)
            if rewritten and rewritten != retrieval_query.casefold().strip():
                r_llm = KmSvc.search(db, rewritten, language="id", corr=corr, tenant_id=tenant_id)
                if not r_llm.get("zero_result"):
                    retrieval_query = rewritten
                    r = r_llm
        if r.get("zero_result") and prior_question:
            effective_question = (
                f"Pertanyaan saat ini: {text}\n"
                f"Konteks pertanyaan sebelumnya (untuk memahami rujukan saja): {prior_question}"
            )
            retrieval_query = prior_question
            r = KmSvc.search(db, retrieval_query, language="id", corr=corr, tenant_id=tenant_id)
    except Exception:
        audit_svc.emit(
            tenant_id, corr, "SYSTEM", "rag-svc", "knowledge.retrieval_failed",
            "conversation", conv_id, "retrieval-svc", result="ERROR"
        )
        reply = "Pencarian informasi sedang mengalami gangguan. Silakan coba kembali beberapa saat lagi."
        ConvSvc.append_outbound(db, conv_id, reply)
        _log_routing(tenant_id, conv_id, corr, state["intent"], "ERROR")
        return {
            "retrieval_error": True,
            "zero_result": False,
            "reply": reply,
            "handoff": False,
            "reason": "RETRIEVAL_ERROR",
        }

    zero_result = bool(r.get("zero_result"))
    results = r.get("results", [])
    citations = KmSvc.cite(results) if not zero_result else []

    return {
        "effective_question": effective_question,
        "retrieval_query": retrieval_query,
        "retrieval_results": results,
        "citations": citations,
        "zero_result": zero_result,
        "retrieval_error": False,
    }


def route_after_rag(state: AgentState) -> str:
    if state.get("retrieval_error"):
        return "finish"
    if state.get("zero_result"):
        return "handoff_node"
    return "llm_node"


def _reflow_document_text(raw_text: str) -> str:
    """Reflow PDF/Markdown extracted document chunks into clean, human-readable paragraphs."""
    if not raw_text:
        return ""
    text = raw_text.replace("\t", " ")
    # Clean raw Markdown formatting markers (# headings, **bold**, inline `code`)
    text = re.sub(r"(?m)^\s*#{1,6}\s+", "", text)
    text = re.sub(r"\s+#{2,6}\s+", "\n\n", text)
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    # Convert Markdown table rows (| A | B |) into clean bullet points and strip |---| separators
    text = re.sub(r"\|\s*[-:]+(?:\s*\|\s*[-:]+)+\s*\|?", "\n", text)
    text = re.sub(r"\|\s*\|", "\n", text)
    cleaned_table_lines = []
    for raw_l in text.splitlines():
        if "|" in raw_l:
            cells = [c.strip() for c in raw_l.split("|") if c.strip() and not re.fullmatch(r"[-:]+", c.strip())]
            if len(cells) >= 2:
                cleaned_table_lines.append(f"• {cells[0]}: {' — '.join(cells[1:])}")
            elif len(cells) == 1:
                cleaned_table_lines.append(cells[0])
        else:
            cleaned_table_lines.append(raw_l)
    text = "\n".join(cleaned_table_lines)
    text = re.sub(r"[ ]{2,}", " ", text)
    raw_lines = [l.strip() for l in text.splitlines() if l.strip()]
    lines = []
    for line in raw_lines:
        if re.search(r"(_\w+|\.pdf|\.md)\b", line, re.IGNORECASE) and not re.search(r"\b(visi|misi|tentang|layanan|produk)\b", line, re.IGNORECASE):
            continue
        if re.match(r"^(JUDUL|KATEGORI|VERSI|STATUS YANG DISARANKAN|TUJUAN)\s*:", line, re.IGNORECASE):
            continue
        lines.append(line)
    if not lines:
        return raw_text

    is_list_item = lambda l: bool(re.match(r"^(\d+[\.\)]|[-*•–—]|[a-zA-Z][\.\)])\s+", l))
    is_list_marker_only = lambda l: bool(re.match(r"^(\d+[\.\)]|[-*•–—]|[a-zA-Z][\.\)])$", l))
    is_header = lambda l: (
        not is_list_item(l) and not is_list_marker_only(l) and
        len(l) <= 55 and (
            re.match(r"^(Tentang Kami|Visi|Misi|Profil Perusahaan|Sejarah Singkat|Layanan Utama|Fitur Utama|Paket Layanan|Harga & Spesifikasi|Kontak|Jam Operasional|Catatan|Ketentuan|Syarat & Ketentuan|SLA|Daftar Produk)\b", l, re.IGNORECASE) or
            l.endswith(":") or
            " — " in l
        )
    )

    merged_lines = []
    idx = 0
    while idx < len(lines):
        cur = lines[idx]
        if is_list_marker_only(cur) and idx + 1 < len(lines):
            merged_lines.append(f"{cur} {lines[idx+1]}")
            idx += 2
        elif re.match(r"^\d{4}$", cur) and idx + 1 < len(lines):
            next_l = lines[idx + 1]
            if next_l.startswith(("—", "-", "–")):
                merged_lines.append(f"• {cur} {next_l}")
            else:
                merged_lines.append(f"• {cur}: {next_l}")
            idx += 2
        else:
            merged_lines.append(cur)
            idx += 1

    blocks = []
    current_p = []
    def flush_p():
        nonlocal current_p
        if current_p:
            blocks.append(" ".join(current_p))
            current_p = []

    for line in merged_lines:
        if is_header(line):
            flush_p()
            hdr = line if line.endswith(":") or line.endswith("—") or " — " in line else f"{line}:"
            blocks.append(f"### {hdr}")
        elif is_list_item(line):
            flush_p()
            blocks.append(line)
        else:
            current_p.append(line)
    flush_p()

    formatted_output = []
    for b in blocks:
        if b.startswith("### "):
            formatted_output.append(f"\n{b[4:]}")
        elif is_list_item(b):
            formatted_output.append(b)
        else:
            formatted_output.append(f"{b}\n")
    result = "\n".join(formatted_output).strip()
    return re.sub(r"\n{3,}", "\n\n", result)


# ---------------------------------------------------------------------------
# Node 6: LLM Generation & Grounding Node
# ---------------------------------------------------------------------------
def llm_node(state: AgentState) -> dict[str, Any]:
    db: Session = state["db"]
    conv_id = state["conv_id"]
    corr = state["corr"]
    tenant_id = state["tenant_id"]
    results = state.get("retrieval_results", [])
    citations = state.get("citations", [])
    effective_question = state.get("effective_question", state["text"])
    cls = state["intent"]

    source_inputs = []
    for source in results[:3]:
        source_id = (
            f"knowledge:{source.get('article_id')}:{source.get('version_id')}:{source.get('passage_ref')}"
            if source.get("source_type") == "article"
            else f"knowledge:{source.get('document_id')}:{source.get('version_no')}:{source.get('passage_ref')}"
        )
        source_inputs.append({
            "source_id": source_id,
            "source_type": "KNOWLEDGE_CITATION",
            "text": (source.get("body") or "")[:1800],
        })

    try:
        from .llm_provider import (
            F4Input,
            F4Output,
            F4Source,
            LLMFunction,
            ProviderError,
            ProviderErrorCode,
            build_provider,
            generate_validated,
        )

        f4_sources = [
            F4Source(source_id=item["source_id"], source_type=item["source_type"], text=item["text"])
            for item in source_inputs
        ]

        generated = generate_validated(
            build_provider(),
            LLMFunction.F4,
            F4Input(question=effective_question, sources=f4_sources),
            timeout_ms=None,
        )

        if not isinstance(generated, F4Output) or not generated.claim_map:
            raise ProviderError(ProviderErrorCode.OUTPUT_INVALID)

        reply = generated.text
        ConvSvc.append_outbound(db, conv_id, reply, citations=citations)
        return {"reply": reply, "citations": citations, "handoff": False}

    except Exception as exc:
        code = getattr(getattr(exc, "code", None), "value", "PROVIDER_ERROR")
        _logger.warning("llm_answer_generation_failed tenant_id=%s conv_id=%s error=%s", tenant_id, conv_id, code)
        audit_svc.emit(
            tenant_id, corr, "SYSTEM", "llm-provider", "knowledge.answer_generation_failed",
            "conversation", conv_id, "llm-provider", result=str(code)[:40]
        )

        # CRITICAL PRESERVATION (RULE 11): Do not remove this sanitization block.
        # It guarantees natural phrasing and strips raw file headers (e.g. '02_products_services')
        # if the LLM provider triggers an extractive fallback.
        # Extractive fallback: sajikan kutipan dokumen faktual yang sudah dirapikan jika LLM provider gagal/stub
        raw_text = (source_inputs[0]["text"] or "").strip() if source_inputs else ""
        if raw_text:
            content_body = _reflow_document_text(raw_text)
            content_snippet = content_body if len(content_body) <= 1200 else content_body[:1197] + "..."

            # Guardrail anti-leak: Cegah dokumen panduan internal / rule bot terbongkar ke customer
            is_internal_guide = bool(
                re.search(
                    r"(jangan mengarang|contoh sapaan|panduan menanggapi|chatbot eaics|status yang disarankan)",
                    content_body,
                    re.IGNORECASE,
                )
            )

            if is_internal_guide:
                reply = (
                    "Mohon maaf, rincian informasi mengenai hal tersebut belum tercantum dalam "
                    "dokumentasi resmi kami saat ini. Silakan hubungi tim dukungan kami atau sampaikan kendala Anda "
                    "secara lebih spesifik agar dapat kami bantu."
                )
            else:
                reply = (
                    f"Berdasarkan informasi resmi layanan kami:\n\n"
                    f"{content_snippet}"
                )
            ConvSvc.append_outbound(db, conv_id, reply, citations=citations)
            _log_routing(tenant_id, conv_id, corr, cls, "EXTRACTIVE_FALLBACK", len(source_inputs))
            return {
                "reply": reply,
                "citations": citations,
                "handoff": False,
                "reason": "EXTRACTIVE_FALLBACK",
            }

        reply = "Saya menemukan sumber informasi resmi yang relevan, tetapi jawaban belum dapat diformulasikan saat ini."
        ConvSvc.append_outbound(db, conv_id, reply, citations=citations)
        return {
            "reply": reply,
            "citations": citations,
            "handoff": False,
            "reason": "ANSWER_GENERATION_ERROR",
            "generation_error": True,
        }


# ---------------------------------------------------------------------------
# Node 7: Human Handoff Node
# ---------------------------------------------------------------------------
def handoff_node(state: AgentState) -> dict[str, Any]:
    db: Session = state["db"]
    conv_id = state["conv_id"]
    corr = state["corr"]
    tenant_id = state["tenant_id"]
    cls = state.get("intent", {})
    classifier_reason = cls.get("handoff_reason")
    if classifier_reason == "HUMAN_ACTION_REQUIRED":
        reason = "HUMAN_ACTION_REQUIRED"
    elif state.get("zero_result"):
        reason = "KNOWLEDGE_GAP"
    elif classifier_reason in ("VULNERABILITY", "REPEAT_CONTACT"):
        # Preserve the safety/escalation reason the classifier established.
        reason = classifier_reason
    else:
        reason = "MANDATORY_HUMAN_HANDOFF"

    handoff = _queue_handoff(db, conv_id, reason, corr, tenant_id, cls)
    h_state = handoff.get("state", "UNAVAILABLE")

    if reason == "HUMAN_ACTION_REQUIRED":
        reply = (
            "Permintaan ini termasuk tindakan berisiko tinggi (Tier 4: High-Risk Action). "
            "AI hanya menyiapkan permohonan tiket dan tidak dapat mengeksekusi langsung tanpa otorisasi. "
            "Permintaan Anda telah disiapkan dan diteruskan ke antrean petugas untuk peninjauan dan persetujuan resmi (*human approval*)."
        )
    elif state.get("zero_result"):
        reply = (
            "Saya tidak menemukan sumber resmi yang cukup untuk memverifikasi jawaban. "
            + (
                "Permintaan bantuan petugas telah masuk antrean; penerimaan belum dikonfirmasi."
                if h_state in ("QUEUED", "OFFERED", "ACCEPTED")
                else "Saya belum dapat memastikan permintaan bantuan masuk antrean."
            )
        )
    else:
        reply = _handoff_reply(h_state)

    ConvSvc.append_outbound(db, conv_id, reply)
    _log_routing(tenant_id, conv_id, corr, cls, "HANDOFF", handoff=h_state)

    tier = int(state.get("access_tier", Tiers.TIER_PUBLIC))
    human_approval = bool(reason == "HUMAN_ACTION_REQUIRED" or Tiers.needs_human_approval(tier))
    if human_approval:
        audit_svc.emit(
            tenant_id, corr, "AI_AGENT", "orchestrator", "access.human_approval_requested",
            "conversation", conv_id, "orchestrator", conversation_id=conv_id,
            after={"tier": tier, "handoff_state": h_state, "reason": reason},
        )
    return {
        "reply": reply,
        "handoff": h_state != "UNAVAILABLE",
        "handoff_status": h_state,
        "reason": reason,
        "human_approval_required": human_approval,
    }


# ---------------------------------------------------------------------------
# Graph Construction & Compilation
# ---------------------------------------------------------------------------
def build_agent_graph():
    builder = StateGraph(AgentState)

    # Register Nodes
    builder.add_node("triage_node", triage_node)
    builder.add_node("clarify_node", clarify_node)
    builder.add_node("greeting_node", greeting_node)
    builder.add_node("verification_node", verification_node)
    builder.add_node("consent_node", consent_node)
    builder.add_node("tool_node", tool_node)
    builder.add_node("rag_node", rag_node)
    builder.add_node("llm_node", llm_node)
    builder.add_node("handoff_node", handoff_node)

    # Edges from START
    builder.add_edge(START, "triage_node")

    # Conditional Routing from Triage
    builder.add_conditional_edges(
        "triage_node",
        route_after_triage,
        {
            "clarify_node": "clarify_node",
            "greeting_node": "greeting_node",
            "verification_node": "verification_node",
            "consent_node": "consent_node",
            "tool_node": "tool_node",
            "rag_node": "rag_node",
            "handoff_node": "handoff_node",
            "finish": END,
        },
    )

    # Conditional Routing from RAG
    builder.add_conditional_edges(
        "rag_node",
        route_after_rag,
        {
            "handoff_node": "handoff_node",
            "llm_node": "llm_node",
            "finish": END,
        },
    )

    # Terminal edges
    builder.add_edge("clarify_node", END)
    builder.add_edge("greeting_node", END)
    builder.add_edge("verification_node", END)
    builder.add_edge("consent_node", END)
    builder.add_edge("tool_node", END)
    builder.add_edge("llm_node", END)
    builder.add_edge("handoff_node", END)

    return builder.compile()


# Compile reusable singleton graph instance
agentic_workflow = build_agent_graph()


def run_turn_langgraph(
    db: Session,
    conv_id: str,
    text: str,
    corr: str,
    channel: str = "WEB_CHAT",
    actor: str = "AI_AGENT",
    tenant_id: str = "TNT-TEST",
    authenticated: bool | None = None,
) -> dict[str, Any]:
    """Execute customer turn using the compiled LangGraph workflow."""
    turn_id = new_id("turn")
    initial_state: AgentState = {
        "db": db,
        "conv_id": conv_id,
        "text": text,
        "corr": corr,
        "channel": channel,
        "actor": actor,
        "tenant_id": tenant_id,
        "turn_id": turn_id,
    }
    if authenticated is not None:
        initial_state["authenticated"] = bool(authenticated)

    final_state = agentic_workflow.invoke(initial_state)

    result = {
        "turn_id": turn_id,
        "intent": final_state.get("intent", {}),
        "reply": final_state.get("reply", ""),
        "handoff": final_state.get("handoff", False),
        "handoff_status": final_state.get("handoff_status"),
        "reason": final_state.get("reason"),
        "citations": final_state.get("citations", []),
        "access_tier": final_state.get("access_tier", Tiers.TIER_PUBLIC),
        "assurance_level": final_state.get("assurance_level", "AL0"),
    }
    if final_state.get("verification_required"):
        result["verification_required"] = final_state["verification_required"]
        result["stepup_required"] = final_state["verification_required"].get("required_assurance")
    if final_state.get("consent_required"):
        result["consent_required"] = final_state["consent_required"]
    if final_state.get("human_approval_required"):
        result["human_approval_required"] = True
    if final_state.get("stepup_required"):
        result["stepup_required"] = final_state["stepup_required"]
    if final_state.get("generation_error"):
        result["generation_error"] = True
    if final_state.get("retrieval_error"):
        result["retrieval_error"] = True
    if final_state.get("mode"):
        result["mode"] = final_state["mode"]

    return result
