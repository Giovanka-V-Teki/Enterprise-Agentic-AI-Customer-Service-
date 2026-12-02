# Dokumentasi Perbaikan — Agentic AI RAG-First & Query Expansion

**Tanggal:** 2026-12-01  
**File Diubah:**
- `app/modules/agent_graph.py`
- `tests/test_agent_graph.py`

---

## 1. Latar Belakang Masalah
Sebelumnya, ketika nasabah menyampaikan keluhan atau pertanyaan dengan bahasa sehari-hari yang tidak cocok dengan daftar kata kunci statis di `app/modules/intent.py` (misalnya *"Kenapa aplikasi saya keluar sendiri terus pas mau dipakai?"*), alur LangGraph langsung memicu `decision = "HANDOFF"` (`UNKNOWN_INTENT`) dan meneruskan kasus ke `cs_agent` **tanpa terlebih dahulu memeriksa dokumen/artikel yang sudah diunggah di Knowledge Base**.

Selain itu, pencarian leksikal langsung pada kalimat percakapan panjang berisiko menghasilkan `zero_result` jika istilah nasabah menggunakan bahasa santai/sinonim yang berbeda dari teks SOP resmi di Knowledge Base.

---

## 2. Solusi yang Diterapkan

### A. Routing *RAG-First Before Handoff* (`route_after_triage`)
- Memisahkan **Mandatory Handoff Ketat** (`_is_strict_mandatory_handoff`) dari handoff umum:
  - **Tetap wajib handoff langsung ke `handoff_node`** untuk kondisi keamanan & kepatuhan kritis:
    - Indikasi penipuan/fraud (`CMP_FRAUD_SUSPICION`, `safety_flag`)
    - Nasabah secara eksplisit meminta berbicara dengan petugas manusia (`HUMAN_REQUESTED`)
    - Komplain perilaku staf (`CMP_STAFF_CONDUCT`)
    - Aksi berisiko tinggi / terlarang (`HUMAN_ACTION_REQUIRED`, Tier 4 `needs_human_approval`)
    - Prioritas nasabah rentan / kontak berulang (`VULNERABILITY_PRIORITY`, `REPEATED_CONTACT`)
  - **Untuk keluhan & pertanyaan bebas lainnya (termasuk `UNKNOWN_INTENT`):** diarahkan ke **`rag_node` terlebih dahulu** untuk mencoba menyelesaikan masalah berdasarkan Knowledge Base yang diunggah.
  - Jika Knowledge Base **menemukan jawaban relevan**, `llm_node` menyusun jawaban ramah manusia beserta sitasi sumber tanpa handoff prematur (`handoff = False`).
  - Jika Knowledge Base **tidak menemukan jawaban (`zero_result = True`)**, `route_after_rag` tetap melakukan fallback jujur ke `handoff_node` (`KNOWLEDGE_GAP`).

### B. *Query Expansion* Bahasa Sehari-hari (`_expand_retrieval_query` di `rag_node`)
- Saat pencarian pertama pada teks asli mengembalikan `zero_result = True`, `rag_node` menormalkan teks nasabah (menghapus *stopwords* percakapan bahasa Indonesia) dan memperluas sinonim keluhan umum ke istilah baku perbankan/SOP (mis. `keluar sendiri`/`crash` → `gangguan layanan kendala teknis troubleshooting`, `kepotong`/`dobel` → `salah debet sengketa transaksi refund`), lalu mencoba ulang `KmSvc.search()` sebelum menyerah ke handoff.

---

## 3. Perbandingan Before vs After

| Aspek | Before | After |
| :--- | :--- | :--- |
| **Keluhan bahasa bebas yang ada solusinya di KB** | Langsung `UNKNOWN_INTENT → handoff_node` (dilempar ke `cs_agent` tanpa cek KB). | Masuk `rag_node` dulu → AI mencoba menyelesaikan masalah dengan panduan dari KB + sitasi. |
| **Bahasa santai / sinonim (mis. *"keluar sendiri"*, *"kepotong dobel"*)** | Sering `zero_result` karena tidak persis sama dengan teks dokumen SOP. | Diperluas otomatis via `_expand_retrieval_query()` sebelum fallback ke handoff. |
| **Keluhan yang memang tidak ada di KB** | Handoff ke `cs_agent`. | Tetap handoff jujur ke `cs_agent` (`KNOWLEDGE_GAP`) setelah KB diperiksa. |
| **Fraud / Minta CS / Aksi Terlarang** | Mandatory handoff langsung. | **Tetap mandatory handoff langsung** (invarian keamanan terjaga 100%). |

---

## 4. Verifikasi
- `tests/test_agent_graph.py::test_rag_first_resolves_everyday_complaint_from_knowledge_base_before_handoff`
- Regresi penuh: `tests/test_agent_graph.py`, `tests/test_rag_chat.py`, `tests/test_customer_conversations.py`, `tests/test_customer_complaints.py`.


---

## 5. Peningkatan Lanjutan — *KB-Aware LLM Query Rewriting* (Tier 3)
Agar sistem tidak bergantung pada penambahan daftar sinonim manual satu per satu untuk ribuan variasi bahasa/slang nasabah:
- Ditambahkan `_list_tenant_kb_titles(db, tenant_id)` dan `_llm_rewrite_kb_query(text, kb_titles)` di `app/modules/agent_graph.py`.
- Alur pencarian di `rag_node` kini berjalan bertingkat (4 lapis):
  1. **Lapis 1 (Cepat, 0ms ekstra):** Pencarian langsung pada teks asli nasabah.
  2. **Lapis 2 (Offline/Deterministik):** Ekspansi sinonim & hapus *stopwords* (`_expand_retrieval_query`).
  3. **Lapis 3 (*KB-Aware LLM Query Rewriting* via Gemini):** Jika masih `0` hasil dan `LLM_PROVIDER=gemini` aktif, Gemini membaca daftar judul dokumen KB yang tersedia di tenant dan mengubah bahasa bebas/slang/typo nasabah menjadi 3–6 kata kunci pencarian baku yang relevan (atau `NONE` jika memang di luar cakupan KB).
  4. **Lapis 4 (Konteks Lanjutan):** Menggunakan pertanyaan nasabah sebelumnya jika berupa pertanyaan tindak lanjut.
- Ditambahkan pembersihan simbol Markdown mentah (`#`, `##`, `**`, `` ` ``) pada `_reflow_document_text()` agar jawaban dari file `.md` tampil bersih dan ramah manusia.
