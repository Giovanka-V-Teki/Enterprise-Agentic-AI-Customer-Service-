# SOP Service Request (KB-SOP-SR) — Nusantara Prima Bank

**KB-SOP-SR-001 — Blokir kartu debit/kredit**
1. Nasabah melaporkan kartu hilang/dicurigai disalahgunakan.
2. AI melakukan step-up authentication (OTP + verifikasi data nasabah).
3. AI mengonfirmasi detail kartu yang akan diblokir.
4. Nasabah mengonfirmasi tindakan.
5. AI menjalankan tool blokir kartu (tindakan reversible-terbatas, tercatat di audit trail).
6. Nasabah menerima konfirmasi dan nomor referensi.
7. Jika dicurigai fraud aktif, kasus otomatis di-escalate ke human agent/Complaint Officer.

**KB-SOP-SR-002 — Perubahan data nasabah (nomor HP, alamat, email)**
Termasuk Sensitive Request. Memerlukan step-up authentication dan, untuk perubahan data inti (nama, NIK), wajib verifikasi dokumen dan persetujuan human agent — AI tidak dapat mengeksekusi sendiri.

**KB-SOP-SR-003 — Pengajuan refund/pembatalan transaksi**
AI mengumpulkan data transaksi dan alasan, menyusun request terstruktur, lalu meneruskan ke workflow approval sesuai kebijakan (beberapa jenis refund otomatis untuk kasus sederhana dan terverifikasi, kasus lain wajib human approval).

**KB-SOP-SR-004 — Kenaikan limit transaksi**
Memerlukan step-up authentication dan, jika melebihi ambang batas kebijakan NPB, wajib persetujuan human agent/supervisor.

**Prinsip umum Service Request:** tidak ada eksekusi tindakan sensitif tanpa otorisasi yang sah; setiap tindakan memiliki reason, aktor, waktu, dan audit event.
