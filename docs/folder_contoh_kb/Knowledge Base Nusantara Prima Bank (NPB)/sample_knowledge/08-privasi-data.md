# Privasi & Perlindungan Data Nasabah (KB-PRIV) — Nusantara Prima Bank

**KB-PRIV-001 — Prinsip pengelolaan data nasabah**
Data nasabah (identitas, transaksi, dokumen) hanya boleh diakses sesuai permission dan tujuan layanan yang diminta. Data sensitif (dokumen identitas, data finansial) wajib dienkripsi saat transit dan disimpan dengan data masking pada log/percakapan bila tidak diperlukan secara eksplisit.

**KB-PRIV-002 — Konsisten dengan prinsip pelindungan konsumen sektor jasa keuangan**
Pengelolaan data NPB dirancang selaras dengan prinsip pelindungan aset, privasi, dan data konsumen yang diatur dalam kerangka pelindungan konsumen sektor jasa keuangan di Indonesia (lihat `11-referensi-regulasi.md`, KB-REG-003), serta prinsip pelindungan data pribadi dalam UU Pelindungan Data Pribadi (lihat KB-REG-004): pembatasan tujuan pengumpulan data, persetujuan (consent) eksplisit untuk pemrosesan data sensitif, hak nasabah untuk mengakses dan meminta koreksi datanya, serta kewajiban notifikasi bila terjadi kebocoran data.

**KB-PRIV-003 — Larangan untuk AI terkait data**
AI dilarang mengirim data sensitif nasabah ke layanan AI publik di luar lingkungan terkontrol, dilarang menyimpan credential dalam kode atau log percakapan, dan dilarang menggunakan data nasabah nyata (seluruh data pada platform capstone bersifat sintetis).

**KB-PRIV-004 — Data retention**
Percakapan dan tool-call log disimpan sesuai kebijakan retensi data NPB (indikatif: data transaksi dan complaint disimpan minimal 5 tahun mengikuti praktik umum kearsipan perbankan; data log teknis dapat memiliki retensi lebih pendek sesuai kebijakan internal).
