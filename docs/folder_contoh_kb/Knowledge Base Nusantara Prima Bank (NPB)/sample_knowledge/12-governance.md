# Governance & Maintenance Knowledge Base (KB-GOV) — Nusantara Prima Bank

**KB-GOV-001 — Access level artikel**
Public (bisa diakses AI tanpa login nasabah: FAQ umum, info produk publik), Customer (perlu autentikasi nasabah: status akun, SOP yang menyebut data pribadi), Internal (hanya human agent/Agent Copilot: agent guide, prosedur internal detail), Restricted (supervisor/compliance: kebijakan fraud detail, matriks eskalasi sensitif).

**KB-GOV-002 — Siklus review**
FAQ dan info produk direview setiap 6 bulan atau saat ada perubahan produk. SOP complaint dan SLA direview setiap kali ada perubahan kebijakan internal atau regulasi acuan (KB-REG). Artikel keamanan (KB-SEC) direview minimal setiap tahun atau setelah insiden keamanan.

**KB-GOV-003 — Versioning & approval**
Setiap perubahan artikel menghasilkan versi baru; versi lama tetap tersimpan untuk audit trail. Artikel baru/revisi wajib melalui approval Knowledge Manager sebelum berstatus Approved dan dapat di-retrieve oleh RAG. Artikel berstatus Draft tidak boleh digunakan AI untuk menjawab nasabah.

**KB-GOV-004 — Expiry & feedback loop**
Setiap artikel memiliki expiry date; artikel yang lewat expiry otomatis ditandai untuk review. Feedback dari QA Analyst, human agent, dan customer rating atas jawaban AI digunakan untuk perbaikan/koreksi artikel secara berkelanjutan.

**KB-GOV-005 — Citation wajib**
Setiap jawaban AI yang bersumber dari knowledge base wajib membawa citation ke Article ID sumbernya (contoh: "KB-FAQ-004"), agar dapat ditelusuri pada audit trail dan dievaluasi akurasinya oleh QA.

---

*Dokumen ini adalah starting point knowledge base untuk Nusantara Prima Bank dan dapat diperluas sesuai kebutuhan masing-masing workstream (Group A: inquiry/service request; Group B: complaint/SLA/handoff) pada capstone.*
