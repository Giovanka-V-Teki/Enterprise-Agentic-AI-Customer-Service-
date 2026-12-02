# SOP Inquiry (KB-SOP-INQ) — Nusantara Prima Bank

**KB-SOP-INQ-001 — Alur inquiry standar**

1. Nasabah mengajukan pertanyaan (status transaksi/order/klaim/refund/tagihan).
2. AI mengenali intent dan kebutuhan autentikasi.
3. Jika perlu, nasabah diverifikasi sesuai level risiko (lihat `07-keamanan-otentikasi.md`, KB-SEC-001).
4. AI memanggil tool resmi (get_transaction_status, get_customer_profile, dll) — tidak pernah mengakses database secara langsung.
5. AI menyusun jawaban berbasis data yang diterima dari tool, bukan dari ingatan model.
6. Jawaban melewati safety & quality check sebelum dikirim.
7. Interaksi dan tool call dicatat pada audit trail.

**KB-SOP-INQ-002 — Inquiry yang dapat diselesaikan otomatis tanpa human agent**
Status transaksi, status order, status pengajuan klaim, status refund, informasi tagihan, riwayat layanan, informasi produk publik (tanpa login).

**KB-SOP-INQ-003 — Inquiry yang wajib diarahkan ke klarifikasi atau human**
Jika confidence intent rendah, data tidak ditemukan pada sistem, atau nasabah meminta penjelasan di luar cakupan tool yang tersedia.
