# Keamanan & Otentikasi (KB-SEC) — Nusantara Prima Bank

**KB-SEC-001 — Empat tingkat autentikasi berdasarkan risiko tindakan**

| Level | Jenis Akses | Kontrol | Contoh |
|---|---|---|---|
| 1. Public Information | Tanpa login | – | Informasi produk, jam layanan, FAQ umum |
| 2. Personal Inquiry | Customer authentication | Login (PIN/biometrik) atau OTP dasar | Status order, status transaksi, saldo |
| 3. Sensitive Request | Step-up verification | OTP tambahan + verifikasi data, consent capture | Blokir kartu, perubahan data, kenaikan limit |
| 4. High-Risk Action | AI hanya menyiapkan request | Wajib human approval atau proses eksternal aman | Pencairan dana besar, perubahan kepemilikan rekening, kasus fraud |

Prinsip: security question tidak boleh menjadi satu-satunya kontrol. Semakin besar dampak tindakan, semakin kuat verifikasi yang diminta.

**KB-SEC-002 — Kontrol pendukung**
Session authentication, OTP (simulator untuk capstone), step-up authentication, consent capture, access token, session expiry (indikatif 10–15 menit tanpa aktivitas untuk sesi finansial), failed-auth handling (lockout sementara setelah percobaan gagal berulang), dan audit trail untuk setiap event autentikasi.

**KB-SEC-003 — Batas akses data oleh AI**
AI tidak memiliki akses langsung ke database. Seluruh akses data melalui service/API yang terkontrol, terautentikasi, dan tercatat pada audit trail. Tool-level permission ditentukan oleh sistem (policy engine), bukan oleh isi percakapan atau instruksi dalam pesan nasabah — ini adalah kontrol utama terhadap risiko prompt injection.

**KB-SEC-004 — Hal yang tidak boleh dilakukan AI (hard constraint)**
AI tidak boleh mentransfer dana, tidak boleh mengubah data sensitif nasabah tanpa otorisasi, tidak boleh menentukan permission aksesnya sendiri, dan tidak boleh mengakses data nasabah lain di luar sesi yang sedang diverifikasi.
