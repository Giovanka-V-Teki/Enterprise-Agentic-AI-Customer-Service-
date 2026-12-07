# Panduan Deploy Online EAICS (Backend Render + Frontend Vercel)

Panduan ini menjelaskan cara meng-online-kan backend **EAICS (FastAPI + PostgreSQL)** dan menghubungkannya dengan frontend **Vercel** (`https://enterprise-agentic-ai-customer-serv.vercel.app`) secara aman untuk keperluan demo dan evaluasi Capstone Project.

---

## 1. Deploy Backend + PostgreSQL ke Render.com

### Opsi A — Menggunakan Blueprint (`render.yaml`, Paling Cepat)
1. Login ke [render.com](https://render.com) menggunakan akun GitHub.
2. Klik **New + → Blueprint**, pilih repositori `Enterprise-Agentic-AI-Customer-Service-` (branch yang sudah berisi `render.yaml`).
3. Render otomatis membuat 2 layanan:
   - **`eaics-db`** (PostgreSQL Free, Region Singapore)
   - **`eaics-backend-api`** (Docker Web Service menggunakan `Dockerfile`)
4. Isi variabel rahasia yang diminta (`sync: false`):
   - `LLM_API_KEY`: API key Gemini Anda (jika kosong, ubah `LLM_PROVIDER=stub`).
   - `DEV_CUSTOMER_PASSWORD`: password demo nasabah (minimal **20 karakter**, mis. `DemoCustomerPass!2026`).
   - `DEV_STAFF_ACCOUNTS`: JSON daftar akun demo staf per peran (password masing-masing minimal **20 karakter**), contoh:
     ```json
     {
       "agent_demo": {"password": "DemoAgentPassword!2026", "actor_id": "STAFF-AGT-001", "role": "cs_agent", "tenant_id": "tenant-demo-001"},
       "officer_demo": {"password": "DemoOfficerPass!2026", "actor_id": "STAFF-OFF-001", "role": "complaint_officer", "tenant_id": "tenant-demo-001"},
       "supervisor_demo": {"password": "DemoSupervisor!2026!", "actor_id": "STAFF-SUP-001", "role": "supervisor", "tenant_id": "tenant-demo-001"},
       "km_demo": {"password": "DemoKnowledgeMgr!2026", "actor_id": "STAFF-KM-001", "role": "knowledge_manager", "tenant_id": "tenant-demo-001"},
       "qa_demo": {"password": "DemoQaAnalystPass!2026", "actor_id": "STAFF-QA-001", "role": "qa_analyst", "tenant_id": "tenant-demo-001"},
       "mgmt_demo": {"password": "DemoManagement!2026!", "actor_id": "STAFF-MGT-001", "role": "management", "tenant_id": "tenant-demo-001"},
       "admin_demo": {"password": "DemoAdminSystem!2026", "actor_id": "STAFF-ADM-001", "role": "admin", "tenant_id": "tenant-demo-001"}
     }
     ```
5. Klik **Apply / Deploy**. Saat container menyala, `Dockerfile` otomatis menjalankan `alembic upgrade head` lalu `uvicorn` pada `$PORT`.
6. Verifikasi backend hidup dengan membuka:
   - `https://<nama-service>.onrender.com/healthz` → `200 OK`
   - `https://<nama-service>.onrender.com/readyz` → `200 OK` (`"status": "ready"`)

---

## 2. Hubungkan Frontend Vercel ke Backend Render

1. Buka dashboard **Vercel** untuk project `enterprise-agentic-ai-customer-serv`.
2. Masuk ke **Settings → Environment Variables**, lalu tambahkan/perbarui:
   - `API_ORIGIN` = `https://<nama-service>.onrender.com` *(HTTPS, tanpa `/` di akhir)*
   - `VITE_ENABLE_DEV_CUSTOMER_AUTH` = `true`
   - `VITE_ENABLE_DEV_STAFF_AUTH` = `true`
3. Buka tab **Deployments → Redeploy** (pastikan branch terbaru yang sudah berisi perbaikan `web-workspace/api/proxy.js` ikut ter-deploy).
4. Uji di `https://enterprise-agentic-ai-customer-serv.vercel.app/`:
   - Buka **Customer Chat** (Tier 1 publik) → kirim pertanyaan produk.
   - Buka **Masuk ke Akun** → login dengan `customer_demo` atau akun staf (`agent_demo`, `supervisor_demo`, `officer_demo`, dll.).
   - Unggah dokumen KB NPB melalui akun `km_demo` di `/knowledge` agar AI langsung menjawab pertanyaan produk dengan sitasi.

---

## 3. Batas Keamanan Mode Demo Online
- `ENVIRONMENT=demo` + `DEMO_ALLOW_PUBLIC_LOGIN=true` **tetap menegakkan JWT HS256 (masa berlaku 15 menit)** dan **RBAC server-side penuh** (tidak pernah memercayai header `X-Role`).
- `ENVIRONMENT=production` dan `staging` tetap **fail-closed** menolak flag login demo/dev.
- `CORS_ALLOWED_ORIGINS` dikunci hanya ke domain frontend Vercel yang diizinkan.
