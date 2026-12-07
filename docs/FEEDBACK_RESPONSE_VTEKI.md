# Tanggapan Feedback Mitra V-TEKI — Pembaruan Status EAICS

Dokumen ini adalah pembaruan atas *Review & Feedback Capstone v1.0.0 — V-TEKI* (hal. 10–11, bagian **5**. Kelompok `enagent-1`). Format tabel (5.3, 5.4, 5.5) sengaja disamakan dengan dokumen feedback agar mudah dibandingkan. Status di bawah mencerminkan **kode terbaru** setelah revisi Fase 1–4 (commit `ffbb672`, `550d55c`, `55b9923`, `666806f`) dan perubahan working tree (omnichannel Telegram, hybrid vector RAG, CoreBank berbasis DB).

> Catatan kejujuran (sesuai `context/ai-workflow-rules.md`): komponen yang masih sintetis (CoreBank/CRM) atau yang belum di-*provisioning* ke cloud tetap ditandai apa adanya, tidak diklaim sebagai operasi produksi nyata.

---

## 5.3 Kelengkapan — pembaruan tabel status domain

Status sebelumnya: **5 dari 15 domain lengkap**. Setelah perbaikan: **14 dari 15 domain `Ada`; 1 domain `Sebagian`** (kanal WhatsApp/Voice tetap di luar lingkup, adapter Telegram masih di working tree).

| Domain (FRD 15 domain) | Status | Catatan |
| --- | --- | --- |
| Percakapan omnikanal | **Sebagian** | Web Chat + Email kanonik (SMTP/Mailpit, thread & OTP email) aktif. Adapter **Telegram** tersedia (`app/modules/telegram_channel.py`, `/v1/channels/telegram/webhook`) namun masih di *working tree* (belum commit). WhatsApp/Voice tetap simulasi / di luar lingkup capstone. |
| Identitas & autentikasi | **Ada** | OTP challenge kini **durable di DB** (`otp_challenges`, hash SHA-256, anti-replay) dan consent durable (`customer_consent` + `GET /v1/customer/chat/consents`) — bukan lagi di memori. Bukti: `tests/test_phase2_durable_otp_and_evidence.py`. |
| Intent & sentimen | **Ada** | Klasifikasi deterministik + LLM query rewriting + deteksi eskalasi sentimen (`app/modules/intent.py`, `agent_graph.py`). |
| Knowledge & RAG | **Ada** | Ingest PDF/DOCX/TXT/**MD**, siklus versi artikel, filter *audience* (customer vs internal), sitasi terverifikasi. Retrieval kini **hybrid lexical + vector** (`_embed_text`/`_cosine_similarity`, `retrieval_mode: hybrid_vector`) di working tree. *Catatan:* embedding lokal deterministik (bukan pgvector produksi). |
| Orkestrasi agentik | **Ada** | LangGraph `StateGraph` + Gemini (`google-genai`) + stub deterministik, guardrail anti-halusinasi, penolakan aman Tier 2/4 (`test_agent_graph.py`, `test_phase4_demo_e2e_and_ai_evidence.py`). |
| Integrasi tool | **Ada (sintetis terkontrol)** | Tool Registry, Policy Engine, daftar `PROHIBITED`, Circuit Breaker, `ALLOW_WITH_APPROVAL` (`tool_gateway.py`). CoreBank kini **persisten di DB** (`BankAccountRow`/`BankCardRow`/`BankTransactionRow`, `account_lookup_db`, `transaction_lookup_db`) — nilai tidak lagi statis di working tree. *Catatan:* data tetap data perbankan sintetis sesuai ketentuan akademik. |
| Layanan & pertanyaan | **Ada** | Portal Nasabah: `/customer/chat`, `/customer/request`, `/customer/requests` (Tier 1 publik hingga pertanyaan terautentikasi & pelacakan status). |
| Keluhan & case | **Ada** | Pengaduan resmi (`POST/GET /v1/customer/complaints`), penegakan `BR-CASE-05`/`BR-CASE-09`, adjudikasi Complaint Officer (`test_customer_complaints.py`, `test_supervisor_officer.py`). |
| Bukti | **Ada** | **Upload multipart nyata** (`POST /v1/evidence/upload`), validasi PDF/PNG/JPG/WEBP maks 5 MB, checksum **SHA-256**, `GET /v1/evidence/{id}/download`, adjudikasi `ACCEPTED`/`REJECTED`, isolasi tenant/pemilik & `BR-EV-04` (`test_phase2_durable_otp_and_evidence.py`). |
| Workspace agen & handoff | **Ada** | Antrean prioritas (`/agent/queue`), Handoff Context Package (TRD §16.4), balasan agen manusia (`ACTIVE_HUMAN`), pembuatan Case terhubung (`test_workspace_read_model.py`). |
| Copilot agen | **Ada** | Ringkasan kronologi AI, riwayat tool, urgensi/sentimen, dan rekomendasi tindakan berlabel pada Handoff Context Package di Workspace Agen. |
| SLA & eskalasi | **Ada** | Kalender jam kerja Asia/Jakarta (`sla_engine.py`), SLA Tick (`AT_RISK` 80%, `BREACHED` 100%), eskalasi, Outbox + DLQ (`worker_runner.py`). |
| QA | **Ada** | Sampling kasus, rubrik 8 dimensi berbasis bukti transkrip sumber (*evaluation provenance*), temuan & tindak lanjut (`qa_db.py`, `QA.jsx`, `test_unit12_qa_workspace.py`). |
| Analitik | **Ada** | Dashboard KPI periode, AI Containment Rate, denominator jujur, ekspor CSV (`analytics_db.py`, `test_unit13_management_metrics.py`). |
| Keamanan & audit | **Ada** | RBAC deny-by-default 8 peran + `ai_agent`, `RBAC-05`, Dual-Custody Approval SHA-256 (`RBAC-02`), Audit Trail hash-chain (`GET /v1/audit/verify`). |

---

## 5.4 Flow dan kesiapan demo — pembaruan

| Pertanyaan | Status & Keterangan |
| --- | --- |
| **Flow jelas?** | **Ya.** Alur terhubung sudah didokumentasikan end-to-end di [`docs/DEMO_SCENARIO.md`](./DEMO_SCENARIO.md): *Nasabah komplain + upload bukti → AI handoff → CS Agent terima antrean & buat Case → Supervisor setujui Dual-Custody (SHA-256) → Complaint Officer verifikasi bukti & tutup Case → verifikasi Audit Hash-Chain.* Diverifikasi otomatis oleh `tests/test_phase4_demo_e2e_and_ai_evidence.py` (2/2 lulus). |
| **Jalan online?** | **Sebagian.** Frontend sudah online di Vercel: `https://enterprise-agentic-ai-customer-serv.vercel.app/`. Backend always-on **belum** di-*provisioning*: Blueprint Render (paid, `render.yaml`) + panduan [`docs/DEPLOY_ONLINE.md`](./DEPLOY_ONLINE.md) (termasuk akun demo per peran) sudah siap, tetapi belum dieksekusi; `API_ORIGIN` Vercel masih mengarah ke tunnel sementara. Lihat bagian 5.5 #1. |

> Menanggapi catatan mitra: status "Sebagian" pada tabel lama memang berasal dari audit internal 20 Oktober. Tabel 5.3 di atas adalah pembaruan per 7 Desember 2026 setelah revisi Fase 1–4.

---

## 5.5 Yang harus dilengkapi — pembaruan status

| No | Perbaikan | Status | Bukti / Catatan |
| :-: | --- | --- | --- |
| 1 | Online-kan backend, kirim link dan akun demo per peran | **Sebagian (siap deploy, menunggu akses eksternal)** | Frontend online: `https://enterprise-agentic-ai-customer-serv.vercel.app/`. Blueprint always-on `render.yaml` (API + PostgreSQL + Key Value + persistent disk) + [`docs/DEPLOY_ONLINE.md`](./DEPLOY_ONLINE.md) + akun demo per peran (customer + staff) sudah disiapkan; proxy Vercel diperbaiki (`web-workspace/api/proxy.js`). **Blocker yang tersisa (butuh akun/rahasia, bukan kode):** (a) buat Blueprint di akun Render; (b) isi `DEV_CUSTOMER_PASSWORD`, `DEV_STAFF_ACCOUNTS`, `LLM_API_KEY` di dashboard Render; (d) migrasi data lokal→cloud; (e) set `API_ORIGIN` Vercel ke origin Render. **Prasyarat deploy (c) sudah beres:** `alembic/env.py` kini *tracked* (commit `87ea715`, rantai migrasi tunggal `0001→0007`) sehingga `alembic upgrade head` pada `Dockerfile` CMD akan berjalan saat start. |
| 2 | Ganti bagian simulasi dengan implementasi nyata (OTP, consent, upload bukti) | **Selesai** | OTP & consent kini durable di DB; upload bukti nyata (multipart + SHA-256) + download + adjudikasi. Bukti: `tests/test_phase2_durable_otp_and_evidence.py` (3/3). Commit `550d55c`. |
| 3 | Tulis skenario demo: nasabah komplain → AI cek status → handoff → agen buat case → supervisor setujui → case ditutup | **Selesai** | [`docs/DEMO_SCENARIO.md`](./DEMO_SCENARIO.md) + `tests/test_phase4_demo_e2e_and_ai_evidence.py` (alur penuh lulus). Commit `666806f`. |
| 4 | Tunjukkan bukti AI: contoh jawaban bersitasi dengan contoh penolakan menjawab | **Selesai** | Bukti AI #1 (jawaban bersitasi KB `Biaya Transfer … Rp2.500`) dan #2 (penolakan aman Tier 4 refund/reversal & guardrail Tier 2 tamu) di `docs/DEMO_SCENARIO.md` §2 dan `test_ai_evidence_1_cited_knowledge_answer_and_2_safe_refusal`. |
| 5 | Ganti dokumen 5 halaman dengan laporan akhir yang sesuai kode terbaru | **Selesai** | File lama `DOKUMENTASI_PROYEK_EAICS.pdf` (5 halaman, path lokal, "Terverifikasi Lengkap") **sudah dihapus** (commit `ffbb672`). Pengganti: `docs/system-architecture.md`, `docs/DEMO_SCENARIO.md`, `docs/DEPLOY_ONLINE.md`, matriks status di README, dan `docs/TECH_STACK_AND_SYSTEM_FLOW.md`. Dokumen terakhir **telah disinkronkan** dengan kode terbaru: 18 unit (bukan 9/17), OTP/consent durable DB, bukti multipart + SHA-256, CoreBank persisten DB, hybrid vector RAG, kanal Email/Telegram, dan tabel `otp_challenges`/`customer_consent`/`evidence_files`/`bank_*`. |

---

## Temuan lain — pembaruan

| Temuan mitra | Status | Tindak lanjut |
| --- | --- | --- |
| `DOKUMENTASI_PROYEK_EAICS.pdf` hanya 5 halaman, bertanggal 4 November, berisi path lokal, berstatus "Terverifikasi Lengkap" | **Selesai** | File dihapus pada commit `ffbb672`. |
| `web-workspace/.env.local` ikut ter-commit | **Selesai** | Di-*untrack* + `.gitignore` diperbarui (commit `ffbb672`). |

---

## Peta perbaikan (feedback → implementasi → bukti)

| Fase | Commit | Cakupan |
| --- | --- | --- |
| Fase 1 | `ffbb672` | Hapus PDF 5 halaman lama; untrack `.env.local`. |
| Fase 2 | `550d55c` | OTP & consent durable DB; upload/download/adjudikasi bukti nyata + UI. |
| Fase 3 | `55b9923` | Proxy Vercel (JWT/multipart); mode demo online aman; Blueprint Render. |
| Fase 4 | `666806f` | Skenario demo E2E + bukti AI bersitasi & penolakan. |
| Working tree | — | Omnichannel Telegram, hybrid vector RAG, CoreBank persisten DB (`tests/test_omnikanal_rag_corebank.py`). |
| Sinkronisasi Dokumen | — | `docs/TECH_STACK_AND_SYSTEM_FLOW.md` disinkronkan dengan kode (untuk feedback 5.5 #5). |

---

## Catatan verifikasi

- `python -m pytest tests/test_agent_graph.py tests/test_customer_complaints.py -v` dengan `DATABASE_URL` SQLite terisolasi → **9 passed**.
- **Risiko konten KB (tindak lanjut, bukan diklaim selesai):** bila suite dijalankan terhadap PostgreSQL lokal yang sudah memuat dokumen KB *"Knowledge Base Keamanan & Eskalasi Wajib"*, `test_mandatory_handoff_in_graph` gagal karena permintaan eksplisit "bicara dengan petugas manusia" dijawab sebagai jawaban dokumen (RAG-first) alih-alih `handoff`. Pada DB bersih/terisolasi test lulus. Perlu ditinjau agar dokumen meta kebijakan tidak menimpa aturan *mandatory handoff* — belum diubah pada revisi ini.
