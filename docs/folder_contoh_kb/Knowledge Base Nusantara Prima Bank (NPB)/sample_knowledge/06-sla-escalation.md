# Escalation Matrix & SLA Policy (KB-SLA) — Nusantara Prima Bank

**KB-SLA-001 — SLA berdasarkan kategori dan severity**

| Kategori | Severity | Target SLA Internal NPB (indikatif) | Batas Maksimal (acuan standar industri) |
|---|---|---|---|
| Inquiry sederhana (status transaksi/order/klaim) | Low | Real-time – selesai dalam percakapan | Tidak berlaku (self-service) |
| Pengaduan lisan yang langsung selesai | Low–Medium | 1 hari kerja | 2–5 hari kerja |
| Pengaduan tertulis / perlu investigasi | Medium | 5–10 hari kerja | 20 hari kerja, dapat diperpanjang 20 hari kerja (maksimal total 40 hari kerja) |
| Salah transfer / dugaan fraud / dampak saldo | High | 3–7 hari kerja untuk update pertama | Mengikuti batas maksimal pengaduan tertulis di atas |
| Kompleks lintas institusi (melibatkan bank lain) | High–Critical | Tergantung respons pihak ketiga, wajib update berkala ke nasabah | Mengikuti batas maksimal pengaduan tertulis; dapat berlanjut ke fasilitasi OJK bila diperlukan |

Catatan: nilai SLA internal NPB di atas bersifat sintetis/dapat dikonfigurasi untuk kebutuhan demo capstone, dan sengaja ditetapkan lebih ketat daripada batas maksimal regulasi (lihat `11-referensi-regulasi.md`, KB-REG-001) sebagai praktik layanan yang baik — bukan klaim bahwa batas regulasi itu sendiri berubah.

**KB-SLA-002 — Automatic escalation triggers**
SLA mendekati tenggat (warning threshold, misalnya 80% waktu terpakai), SLA terlampaui (overdue), sentiment negatif terdeteksi, permintaan eksplisit nasabah untuk bicara dengan manusia, kegagalan tool/API berulang, indikasi fraud, severity tinggi, atau policy exception.

**KB-SLA-003 — Pihak yang menerima notifikasi eskalasi**
Supervisor menerima notifikasi untuk SLA at-risk/overdue. Complaint Officer menerima assignment untuk complaint kompleks. Compliance/Fraud team menerima notifikasi untuk indikasi fraud.

**KB-SLA-004 — SLA pause**
SLA dapat di-pause dengan reason tercatat apabila penyelesaian membutuhkan tindak lanjut pihak ketiga di luar kendali NPB (misalnya menunggu konfirmasi bank penerima pada kasus salah transfer antarbank), dan wajib diberitahukan tertulis kepada nasabah sebelum masa tenggat berakhir.
