# Arsitektur Sistem EAICS (Enterprise Agentic AI Customer Service)

Dokumen ini merangkum arsitektur menyeluruh platform **EAICS** setelah penyelesaian seluruh **18 unit** implementasi (Customer Portal, 7 Role Staff Workspace, LangGraph Agentic AI, RAG Berversi, Dual-Custody Approvals, Omnichannel Email, Durable Workers, dan Observability).

---

## 1. Arsitektur Sistem Menyeluruh (High-Level Architecture)

```mermaid
flowchart TD
    subgraph Channels["1. Kanal & Antarmuka Pengguna (React/Vite SPA + Omnichannel)"]
        CP["Customer Portal (/customer/*) - Chat AI, Komplain, Tracking SLA"]
        SW["Staff Workspace (7 Role Internal) - Agent, Officer, Supervisor, KM, QA, Management, Admin"]
        EM["Omnichannel Email (Unit 18) - Inbound Webhook & Outbound SMTP"]
    end

    subgraph Edge["2. API Gateway, Keamanan & Observability (FastAPI)"]
        CORR["CorrelationMiddleware (X-Correlation-Id)"]
        RBAC["Auth & RBAC Deny-by-Default (JWT HS256, AL0-AL3, Tenant Isolation, RBAC-05)"]
        HLTH["Startup Guard & Probes (/healthz, /readyz 200/503, Redacted Logs)"]
    end

    subgraph Agentic["3. Agentic AI & Knowledge Core"]
        LG["LangGraph StateGraph (app/modules/agent_graph.py)"]
        RAG["Knowledge & RAG Pipeline (Audience Filter: customer vs internal, Sitasi & Versi)"]
        TG["Tool Gateway & Policy Engine (Registry, PROHIBITED List, Circuit Breaker, Approval)"]
        LLM["LLM Provider (Gemini API / Stub Fallback)"]
    end

    subgraph Domain["4. Domain Services (Modular Monolith)"]
        CONV["Conversation, Handoff Queue & Agent Read Model"]
        CASE["Tickets, Complaints, Cases & Adjudication"]
        APPR["Dual-Custody Approvals (SHA-256 Snapshot & Verified Execute)"]
        QA["QA Sampling, Rubric & Evaluation Provenance"]
        ANA["Management Analytics (Time-Window KPI, AI Containment, CSV)"]
        ADM["System Administration (Secret-Safe Config, Tool Registry, Role Matrix)"]
    end

    subgraph Async["5. Durable Workers & External Integrations"]
        WRK["Background Worker Runner (CLI & /internal/workers/*)"]
        SLA["SLA Engine & Tick (AT_RISK 80%, BREACHED 100%, Escalation)"]
        OB["Idempotent Outbox & Dead-Letter Queue (Retry -> DEAD_LETTER -> Requeue)"]
        NTF["Truthful Notification Service (SMTP / UNSUPPORTED_CHANNEL)"]
    end

    subgraph Data["6. Data & Infrastruktur"]
        PG["PostgreSQL 16 (Alembic Single-Head 0001..0006)"]
        MP["Mailpit SMTP (:1025 / UI :8025)"]
        AUD["Append-Only Hash-Chain Audit Trail (SHA-256 Chain + verify_chain)"]
    end

    CP --> CORR
    SW --> CORR
    EM --> CORR
    CORR --> RBAC
    CORR --> HLTH

    RBAC --> LG
    RBAC --> Domain

    LG --> RAG
    LG --> LLM
    LG --> TG
    TG --> APPR
    TG --> Domain

    Domain --> PG
    Domain --> AUD
    ADM --> TG
    ADM --> AUD

    WRK --> SLA
    WRK --> OB
    SLA --> PG
    OB --> PG
    NTF --> MP
    NTF --> PG
    EM --> MP
    HLTH --> PG
```

---

## 2. Alur Keputusan Agentic AI (LangGraph StateGraph)

```mermaid
flowchart LR
    IN["Pesan Nasabah (Web Chat / Email)"] --> INT["Intent & Guardrail Check"]
    INT -->|"Sapaan / Umum"| LLM1["LLM Direct Reply"]
    INT -->|"Pertanyaan Produk/FAQ"| RAG1["Knowledge Retrieval (Audience=customer, Filter Internal Docs)"]
    RAG1 --> LLM2["LLM Grounded Answer + Sitasi"]
    INT -->|"Aksi Perbankan / Sensitif"| POL["Tool Gateway Policy Check (AL0-AL3 & Risk Class)"]
    POL -->|"Butuh Verifikasi"| STEP["Step-Up Verification"]
    POL -->|"WRITE_HIGH"| APV["Dual-Custody Approval Request (Supervisor)"]
    POL -->|"Prohibited / Fraud / Eskalasi"| HND["Mandatory Handoff ke Queue + Handoff Package"]
    POL -->|"ALLOW"| EXEC["Eksekusi Tool Terdaftar + Audit Log"]
```

---

## 3. Pemetaan Lapisan & Modul Utama

| Lapisan | Lokasi Kode Utama | Tanggung Jawab |
| :--- | :--- | :--- |
| **Frontend SPA** | `web-workspace/src/` | Portal Nasabah & 7 Workspace Staff (`App.jsx`, `routes.js`, `Admin.jsx`, `Analytics.jsx`, `Approvals.jsx`, `Audit.jsx`, `KnowledgeManager.jsx`, `QA.jsx`, `SLA.jsx`, `EmailChannelView.jsx`). |
| **API & Middleware** | `app/main.py`, `app/core/` | Routing FastAPI, `CorrelationMiddleware`, JWT + RBAC (`rbac.py`), Hash-Chain Audit (`audit.py`), Startup Guard & Readiness (`startup.py`). |
| **Agentic AI & RAG** | `app/modules/agent_graph.py`, `orchestrator.py`, `knowledge.py` | Loop keputusan LangGraph, retrieval dokumen/artikel berversi, pembersihan metadata, dan integrasi Gemini/Stub. |
| **Governance & Domain** | `tool_gateway.py`, `approvals.py`, `qa_db.py`, `analytics_db.py`, `admin_service.py` | Tool Registry + `PROHIBITED` + Circuit Breaker, Dual-Custody Approval, QA Provenance, Management KPIs, Secret-Safe Admin. |
| **Durable Workers & Storage** | `sla_tick.py`, `outbox.py`, `notification_service.py`, `worker_runner.py`, `alembic/versions/` | SLA Tick, Idempotent Outbox + Dead-Letter Queue, Truthful SMTP Notification, CLI/API Worker Runner, dan migrasi PostgreSQL (`0001`–`0006`). |

---

## 4. Matriks Peran (RBAC) & Route Utama

| Role | Route Utama | Hak Akses & Batas Keamanan |
| :--- | :--- | :--- |
| **`customer`** | `/customer/chat`, `/customer/requests` | Chat AI, pengaduan, tracking SLA; hanya bisa mengakses data miliknya sendiri (`tenant_id` + `actor_id`). |
| **`cs_agent`** | `/agent/queue`, `/agent/conversations`, `/agent/email` | Menerima handoff, membaca paket konteks, membalas nasabah, mengelola tiket/kasus dan email inbox. |
| **`complaint_officer`** | `/complaints` | Investigasi, adjudikasi bukti, dan penyelesaian/penutupan kasus komplain. |
| **`supervisor`** | `/supervisor/approvals`, `/supervisor/sla`, `/supervisor/audit` | Persetujuan dual-custody (`WRITE_HIGH`), monitoring SLA/Outbox/Worker/Notifikasi, serta audit trail & verifikasi hash-chain. |
| **`knowledge_manager`** | `/knowledge` | Manajemen dokumen (ingest/archive/restore), siklus hidup artikel (`DRAFT → IN_REVIEW → PUBLISHED/ARCHIVED`), dan simulasi retrieval RAG. |
| **`qa_analyst`** | `/qa` | Sampling kasus, evaluasi rubrik berbasis bukti percakapan sumber (*evaluation provenance*), dan pelacakan temuan QA. |
| **`management`** | `/management` | Dashboard KPI eksekutif berbasis filter periode, AI Containment Rate, denominator jujur, dan ekspor CSV sesuai filter. |
| **`admin`** | `/admin` | Pengelolaan Tool Registry/Circuit Breaker, matriks Role × Izin, dan konfigurasi runtime **secret-safe** (**RBAC-05**: diblokir dari isi percakapan/PII dan audit supervisor). |
| **`ai_agent`** | *(Service Token Internal)* | Orchestrator LangGraph dengan irisan izin `role × AL × circuit breaker`. |

---

## 5. Batas Keamanan & Kepatuhan Utama (Security Invariants)
1. **Deny-by-Default RBAC & Tenant Isolation:** Semua endpoint terproteksi memverifikasi JWT server-side dan membatasi kueri berdasarkan `tenant_id`.
2. **RBAC-05 (Pemisahan Tugas Admin):** Role `admin` tidak memiliki izin `conversation.read/write` maupun `audit.read`, dan tidak pernah menerima secret/API key/password pada respons API.
3. **Dual-Custody Execution:** Aksi berisiko `WRITE_HIGH` (mis. `card_limit_update`) wajib disetujui supervisor manusia yang berbeda dari pemohon dengan verifikasi SHA-256 argumen sebelum eksekusi.
4. **Tamper-Evident Audit Trail:** Seluruh aksi sensitif dicatat ke rantai hash SHA-256 (`previous_hash -> record_hash`) yang dapat diverifikasi melalui `GET /v1/audit/verify`.
5. **Truthful Operations (No Fake-Success):** Notifikasi tanpa provider/SMTP mati tercatat jujur (`FAILED`/`UNSUPPORTED_CHANNEL`), outbox gagal berulang masuk `DEAD_LETTER`, dan `/readyz` mengembalikan HTTP `503` jika database atau konfigurasi kritis bermasalah.
