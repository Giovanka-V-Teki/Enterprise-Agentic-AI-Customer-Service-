# EAICS — Produk Bersama A+B (FRD/TRD compliant)

Target: TRD §14.5 Minggu 1-5, profil LOCAL. Stack: FastAPI + Postgres/pgvector + Redis + MinIO.

## Struktur (ADR-01 monolit modular)
- `app/core/`: ids (§16.1), audit (§16.7), errors (§16.6), rbac (FRD §4.2), correlation (FR-SEC-005), masking
- `app/contracts/vocabularies.py`: §16.2 V-1..V-18 frozen
- `app/modules/`: `cases.py` (FR-CASE), `evidence.py` (FR-EV), `handoff.py` (§16.4), `sla_engine.py` (ADR-12), `escalation.py`, `approvals.py` (RBAC-02 + hash), `qa.py`, `analytics_copilot.py`
- `app/main.py`: tool B untuk A — `create_crm_ticket`, `create_case`, `evidence_request`, `sla_calculate`, `handoff_request`, `notification_send`
- `synthetic/run.py`: SD-02 seed deterministik + checksum
- `tests/test_b_skeleton.py`: 6 uji E2E-11/12 + kontrak

## Identitas Kelompok & Tautan Aplikasi
- **Kelompok:** `enagent-1` — Yohanes Nevan (`YohanesNevan`), Andriano (`EmperorGinzz01` / `EchoGinDev`), Efrant Emmanuel G. (`EfrantEmmanuelG`)
- **Frontend (Vercel):** `https://enterprise-agentic-ai-customer-serv.vercel.app/`
- **Backend Deploy Blueprint (Render + PostgreSQL):** [render.yaml](render.yaml) & panduan lengkap + akun demo 8 peran di [docs/DEPLOY_ONLINE.md](docs/DEPLOY_ONLINE.md)
- **Arsitektur Sistem Menyeluruh:** [docs/system-architecture.md](docs/system-architecture.md)
- **Skenario Demo End-to-End & Bukti AI:** [docs/DEMO_SCENARIO.md](docs/DEMO_SCENARIO.md)

## Status Kelengkapan 15 Domain FRD (Pembaruan Pasca-Unit 18 & Revisi Fase 1–4)

| No | Domain FRD (15 Domain) | Status Terkini | Bukti Implementasi & Catatan Jujur |
| :-: | :--- | :--- | :--- |
| 1 | **Percakapan Omnikanal** | **Lengkap (Web Chat + Email SMTP)** | Web Chat real-time + kanal Email kanonik (`app/modules/email_channel/`, SMTP/Mailpit, thread & OTP email, `test_email_channel.py`). Kanal WhatsApp/Voice di luar lingkup capstone. |
| 2 | **Identitas & Autentikasi** | **Lengkap (Durable DB)** | JWT HS256 (15 mnt), 4-Tier akses (`AL0`–`AL3`), OTP challenge & lockout durable di DB (`otp_challenges`, hash SHA-256), serta consent durable di DB (`customer_consent` + `GET /v1/customer/chat/consents`). |
| 3 | **Intent & Sentimen** | **Lengkap** | Klasifikasi deterministik + LLM query rewriting + deteksi eskalasi sentimen & mandatori (`app/modules/intent.py`, `agent_graph.py`). |
| 4 | **Knowledge & RAG** | **Lengkap (Lexical RAG + Sitasi)** | Ingest dokumen PDF/DOCX/TXT/MD, siklus versi artikel (`DRAFT→IN_REVIEW→PUBLISHED/ARCHIVED`), filter audience (`CUSTOMER` vs internal), sitasi terverifikasi (`knowledge.py`). *Catatan jujur:* retrieval berbasis lexical + query rewriting (bukan vector embedding). |
| 5 | **Orkestrasi Agentik** | **Lengkap** | LangGraph `StateGraph` (`app/modules/agent_graph.py`) terintegrasi Gemini API (`google-genai`) + stub deterministik, guardrail anti-halusinasi, dan penolakan aman Tier 2/4 (`test_agent_graph.py`, `test_phase4_demo_e2e_and_ai_evidence.py`). |
| 6 | **Integrasi Tool** | **Lengkap (Sintetis Terkontrol)** | Tool Registry, Policy Engine, daftar `PROHIBITED`, Circuit Breaker, dan `ALLOW_WITH_APPROVAL` (`tool_gateway.py`). *Catatan jujur:* eksekusi `corebank.py` menggunakan data perbankan sintetis sesuai ketentuan akademik. |
| 7 | **Layanan & Pertanyaan** | **Lengkap** | Portal Nasabah (`/customer/chat`, `/customer/request`, `/customer/requests`) mendukung Tier 1 publik tanpa login hingga pertanyaan terautentikasi & pelacakan. |
| 8 | **Keluhan & Case** | **Lengkap** | Pengaduan resmi (`POST/GET /v1/customer/complaints`), penegakan `BR-CASE-05`/`BR-CASE-09`, serta adjudikasi Complaint Officer (`ComplaintOfficer.jsx`, `test_customer_complaints.py`, `test_supervisor_officer.py`). |
| 9 | **Bukti (Evidence)** | **Lengkap (Upload File Nyata)** | Upload multipart nyata (`POST /v1/evidence/upload`), validasi PDF/PNG/JPG/WEBP maks 5 MB, checksum SHA-256, `GET /v1/evidence/{id}/download`, adjudikasi `ACCEPTED`/`REJECTED`, isolasi tenant/pemilik & `BR-EV-04` (`test_phase2_durable_otp_and_evidence.py`). |
| 10 | **Workspace Agen & Handoff** | **Lengkap** | Antrean prioritas (`/agent/queue`), Handoff Context Package (`TRD §16.4`), read model percakapan, balasan agen manusia (`ACTIVE_HUMAN`), dan pembuatan Case terhubung (`test_workspace_read_model.py`). |
| 11 | **Copilot Agen** | **Lengkap** | Ringkasan kronologi AI, riwayat tool, urgensi/sentimen, dan rekomendasi tindakan terlabel jelas pada Handoff Context Package di Workspace Agen. |
| 12 | **SLA & Eskalasi** | **Lengkap** | Kalender jam kerja Asia/Jakarta (`sla_engine.py`), worker SLA Tick (`AT_RISK` 80%, `BREACHED` 100%), eskalasi otomatis, Outbox + Dead-Letter Queue (`worker_runner.py`, `SLA.jsx`). |
| 13 | **Quality Assurance (QA)** | **Lengkap** | Sampling kasus, rubrik evaluasi 8 dimensi berbasis bukti transkrip sumber (*evaluation provenance*), pelacakan temuan & tindak lanjut (`qa_db.py`, `QA.jsx`, `test_unit12_qa_workspace.py`). |
| 14 | **Analitik & Manajemen** | **Lengkap** | Dashboard KPI eksekutif berbasis periode, AI Containment Rate, denominator jujur, dan ekspor CSV sesuai filter (`analytics_db.py`, `Analytics.jsx`). |
| 15 | **Keamanan & Audit** | **Lengkap** | RBAC deny-by-default 8 peran + `ai_agent`, `RBAC-05` (admin diblokir dari konten percakapan/bukti/audit), Dual-Custody Approval SHA-256 (`RBAC-02`), dan Audit Trail hash-chain SHA-256 terverifikasi (`GET /v1/audit/verify`). |
## Aturan FRD/TRD yang ditegakkan di kode
- BR-CASE-09: AI usul HIGH/CRITICAL → `severity_confirmed=null`
- BR-CASE-05: close ditolak + sebutkan butir kurang
- BR-EV-01: deskripsi bukti generik → E_VALIDATION
- BR-HO-01/06: paket tak lengkap tetap jalan + `package_complete=false` + defect audit
- RBAC-02: self-approval diblokir; BR-ORC-07: hash argumen dicek
- SLA jam kerja Asia/Jakarta, Jumat 16:30 → Senin (US-SLA-01)
- Audit append-only + hash-chain, trail per correlation_id (US-SEC-01)

## Jalankan (Windows PowerShell)

Profil LOCAL memakai PostgreSQL melalui Docker Compose (TRD §14.5 Minggu 1-5):
```powershell
Copy-Item .env.example .env          # sekali saja
python -m pip install -r requirements.txt
docker compose up -d postgres
python -m pytest tests/ -v           # 11 uji hijau (E2E-11/12 + kontrak §16)
python scripts/smoke_e2e.py          # verifikasi 6 aturan FRD/TRD
python -m uvicorn app.main:app --port 8000
# atau sekali jalan backend+frontend:
.\start-local.ps1
```
- OpenAPI: http://localhost:8000/docs — protected API calls require a signed bearer token from the configured trusted issuer. `X-Role`, `X-Actor-Id`, and `X-Assurance` are not credentials. No interactive login/issuer is included in this repository; configure the trusted issuer and signing keys before using protected routes.
- Frontend workspace (TRD §4.13): `cd web-workspace; npm install; npm run dev` → http://localhost:5173 (proxy `/v1` ke `:8000`).
- Data sintetis SD-02: `python synthetic/run.py --seed 42` (checksum stabil).

Profil Docker penuh (Postgres/pgvector + Redis + MinIO + Mailpit, TRD §5):
```powershell
pip install -r requirements-full.txt  # bila perlu ML/observability di host
docker compose up -d --build          # postgres, redis, minio, mailpit + api :8000
docker compose logs -f api
```
`DATABASE_URL` di `.env` otomatis dipakai. PostgreSQL wajib aktif; aplikasi berhenti dengan pesan koneksi yang jelas bila database tidak tersedia. SQLite hanya dipakai oleh rangkaian tes yang mengatur URL sendiri.

## Deploy demo cloud
Panduan deploy backend **Render (Docker + PostgreSQL)** dan penyambungan ke **Vercel** (`API_ORIGIN` + perbaikan `web-workspace/api/proxy.js`) tersedia di [docs/DEPLOY_ONLINE.md](docs/DEPLOY_ONLINE.md) dan [render.yaml](render.yaml). Profil cloud Docker Compose alternatif tersedia di [DEPLOY_CLOUD.md](DEPLOY_CLOUD.md).

## Troubleshooting 404
- URL yang benar: backend `http://localhost:8000/` (landing info), `http://localhost:8000/docs`, `http://localhost:8000/healthz`;
  UI workspace `http://localhost:5173/`. The current development UI still needs the planned authenticated client integration before it can call protected API routes.
- UI menampilkan `404 ...`: pastikan backend `:8000` sudah jalan — proxy Vite (`vite.config.js`) meneruskan `/v1` dan `/internal` ke `:8000`.
- `npm run dev` langsung exit: gunakan script `dev` bawaan (`vite --port 5173`); flag CLI tak dikenal membuat Vite menolak start.
- Port dipakai: `netstat -ano | findstr "8000 5173"` lalu hentikan proses lama.

## Screenshots

### 🏠 Halaman Utama
![Home EAICS](images/HomeEAICS.png)

### 🔐 Login & Pilih Role
![Login Role](images/LoginRole.png)

### 💬 Customer — Chat AI
![Customer Chat](images/CustomerChat.png)

### 📜 Customer — Riwayat Chat
![Chat History](images/ChatHistory.png)

### 📋 Customer — Form Komplain
![Complaint Customer](images/ComplaintCustomer.png)

### 🔍 Customer — Tracking Status Komplain
![Track Status](images/TrackStatus.png)

### 👤 Customer — Profil
![Profile Customer](images/ProfileCustomer.png)

### 🖥️ Staff — Workbench
![Staff Workbench](images/StaffWorkbench.png)

### 🔄 Staff — Handoff
![Staff Handoff](images/StaffHandoff.png)

### 🎫 Staff — Ticket & Cases
![Ticket Cases](images/TicketCases.png)

### 📚 Admin — Knowledge Base
![Knowledge Base](images/KnowledgeBase.png)

### ➕ Admin — Tambah Knowledge
![Add Knowledge](images/AddKnowledge.png)
