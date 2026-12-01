# FAQ Umum (KB-FAQ) — Nusantara Prima Bank

**KB-FAQ-001 — Jam operasional layanan**
Layanan AI tersedia 24/7 untuk inquiry umum. Human agent tersedia Senin–Jumat 08.00–20.00 WIB dan Sabtu 08.00–14.00 WIB. Di luar jam tersebut, permintaan yang memerlukan human agent akan diantrekan dan diproses pada jam layanan berikutnya.

**KB-FAQ-002 — Cara cek saldo dan mutasi**
Saldo dan mutasi dapat dicek melalui mobile banking NPB, internet banking, ATM, atau dengan bertanya ke AI Service Agent setelah verifikasi identitas (Personal Inquiry — lihat `07-keamanan-otentikasi.md`, KB-SEC-001). AI akan memanggil tool get_transaction_status atau get_customer_profile sesuai data yang diminta.

**KB-FAQ-003 — Jenis transfer domestik yang tersedia**
NPB mendukung transfer sesama NPB (real-time, tanpa biaya), BI-FAST, SKNBI (kliring), dan RTGS untuk nominal besar. Rincian limit ada di KB-FAQ-004.

**KB-FAQ-004 — Limit dan biaya transfer**

| Jalur Transfer | Nominal per Transaksi | Biaya (indikatif) | Karakteristik |
|---|---|---|---|
| Sesama NPB | Mengikuti limit harian nasabah | Gratis | Real-time |
| BI-FAST | Maksimal Rp250.000.000 per transaksi | Maksimal Rp2.500 per transaksi | Real-time, 24/7, antarbank |
| SKNBI (kliring) | Maksimal Rp1.000.000.000 per transaksi | Sesuai tarif SKNBI yang berlaku | Settlement beberapa jam, ada jadwal kliring |
| RTGS | Minimal Rp100.000.001 per transaksi (nominal besar) | Sesuai tarif RTGS yang berlaku | Real-time, untuk nominal besar |

Limit harian transfer nasabah ritel NPB (indikatif, dapat dikonfigurasi): Rp250.000.000/hari untuk kelas reguler, dapat diajukan kenaikan limit melalui Sensitive Request dengan step-up authentication.

**KB-FAQ-005 — Cara mengganti PIN / password**
Penggantian PIN kartu debit dapat dilakukan di ATM atau mobile banking setelah verifikasi OTP. Penggantian password internet/mobile banking memerlukan step-up authentication (lihat KB-SEC-002).

**KB-FAQ-006 — Cara memblokir kartu debit/kredit yang hilang**
Nasabah dapat meminta blokir kartu melalui AI Service Agent atau mobile banking. Ini termasuk kategori Service Request — Sensitive Request yang memerlukan step-up authentication (lihat `04-sop-service-request.md`, KB-SOP-SR-001).

**KB-FAQ-007 — Cara mengetahui status pengaduan**
Setiap pengaduan yang dibuat menghasilkan nomor tiket (ticket number) yang dapat digunakan nasabah untuk memantau status kapan saja melalui channel yang sama atau channel lain (context tetap tersambung).

**KB-FAQ-008 — Biaya administrasi rekening**
Tabungan NPB Smart Saving: biaya admin Rp10.000/bulan (gratis untuk saldo rata-rata di atas Rp1.000.000). Rincian lengkap di `02-produk-layanan.md`, KB-PRD-001.
