# Referensi Regulasi yang Menjadi Acuan Desain (KB-REG) — Nusantara Prima Bank

Seluruh entri berikut adalah regulasi/ketentuan nyata di Indonesia yang dipakai sebagai **referensi desain SOP, SLA, dan kontrol keamanan** pada knowledge base ini. NPB adalah bank fiktif dan tidak benar-benar diawasi oleh otoritas manapun — regulasi ini dicantumkan agar SOP capstone terasa realistis dan dapat dijelaskan ke penguji/dosen.

**KB-REG-001 — PBI Nomor 7/7/PBI/2005 tentang Penyelesaian Pengaduan Nasabah**
Mengatur kewajiban bank menerima dan menyelesaikan pengaduan nasabah, termasuk jangka waktu penyelesaian pengaduan tertulis paling lama 20 hari kerja sejak diterima, yang dapat diperpanjang sekali untuk paling lama 20 hari kerja berikutnya apabila terdapat kondisi tertentu (misalnya pengaduan memerlukan dokumen tambahan atau melibatkan pihak ketiga di luar bank).

**KB-REG-002 — Mekanisme fasilitasi penyelesaian pengaduan oleh OJK**
Apabila nasabah tidak puas dengan hasil penyelesaian internal bank atau bank melewati batas waktu yang ditetapkan, nasabah dapat mengajukan penyelesaian melalui fasilitasi OJK atau lembaga alternatif penyelesaian sengketa sektor jasa keuangan (LAPS SJK), umumnya dalam jangka waktu tertentu sejak hasil penyelesaian pengaduan disampaikan oleh bank.

**KB-REG-003 — POJK Nomor 22 Tahun 2023 tentang Pelindungan Konsumen dan Masyarakat di Sektor Jasa Keuangan**
Menggantikan POJK Nomor 6/POJK.07/2022, berlaku sejak diundangkan pada 22 Desember 2023. Memperkuat prinsip pelindungan konsumen di sektor jasa keuangan, antara lain edukasi keuangan yang memadai, keterbukaan informasi produk/layanan, perlakuan adil dan perilaku bisnis yang bertanggung jawab, pelindungan aset/privasi/data konsumen, serta penanganan pengaduan yang efektif. Regulasi inilah yang menjadi dasar desain prinsip perlindungan konsumen pada `08-privasi-data.md` dan `05-sop-complaint.md`.

**KB-REG-004 — Undang-Undang Nomor 27 Tahun 2022 tentang Pelindungan Data Pribadi (UU PDP)**
Mengatur prinsip umum pemrosesan data pribadi di Indonesia, termasuk kewajiban persetujuan (consent), pembatasan tujuan pengumpulan data, hak subjek data, serta kewajiban pengendali data terhadap keamanan dan notifikasi insiden kebocoran data. Dipakai sebagai acuan desain `08-privasi-data.md`.

**KB-REG-005 — Ketentuan Bank Indonesia terkait sistem pembayaran (BI-FAST, SKNBI, BI-RTGS)**
Menetapkan batas nominal dan skema biaya untuk masing-masing jalur transfer (indikatif: BI-FAST maksimal Rp250 juta per transaksi dengan biaya maksimal Rp2.500 per transaksi bagi nasabah; SKNBI untuk nominal lebih besar; BI-RTGS untuk transaksi bernilai besar dengan nominal minimum tertentu). Dipakai sebagai acuan desain `01-faq.md` (KB-FAQ-004) dan limit transaksi NPB. Nilai aktual dapat berubah sewaktu-waktu sesuai kebijakan Bank Indonesia yang berlaku.

**Catatan governance:** setiap kali regulasi acuan di atas direvisi oleh otoritas terkait, artikel KB-REG dan artikel turunannya (KB-SOP-CMP, KB-SLA, KB-PRIV, KB-FAQ-004) wajib direview ulang oleh Knowledge Manager sebelum versi baru disetujui untuk dipakai AI.
