# SOP Complaint Handling (KB-SOP-CMP) — Nusantara Prima Bank

## Umum

**KB-SOP-CMP-001 — Prinsip dasar penanganan pengaduan**
Setiap pengaduan nasabah dicatat sebagai complaint record (lihat skema data pada KB-SOP-CMP-002), diklasifikasikan berdasarkan taxonomy, diberi severity dan SLA, serta ditelusuri sampai Closed atau Reopened. Prinsip ini sejalan dengan kerangka penyelesaian pengaduan nasabah yang berlaku di industri perbankan Indonesia (lihat `11-referensi-regulasi.md`, KB-REG-001 dan KB-REG-002).

**KB-SOP-CMP-002 — Field wajib complaint record**
Complaint ID, Customer, Channel, Product/Service, Category, Subcategory, Description, Transaction/Order/Claim Reference, Evidence, Severity, Priority, Sentiment, SLA, Assigned Owner, Current Status, Escalation Status, Resolution, Customer Confirmation, Audit History.

**KB-SOP-CMP-003 — Siklus status complaint**
New → Verified → Classified → Assigned → Under Investigation → Pending Customer / Pending Internal Team → Resolved → Customer Confirmation → Closed → (dapat Reopened).

**KB-SOP-CMP-004 — Perbedaan penanganan pengaduan lisan vs tertulis**
Pengaduan lisan yang dapat diselesaikan langsung ditangani maksimal pada hari yang sama hingga beberapa hari kerja (indikatif 2–5 hari kerja tergantung kompleksitas). Pengaduan tertulis atau yang memerlukan investigasi ditangani dengan SLA formal (lihat `06-sla-escalation.md`, KB-SLA-001) yang selaras dengan ketentuan penyelesaian pengaduan nasabah di industri perbankan Indonesia.

**KB-SOP-CMP-005 — Taxonomy kategori complaint (contoh, dapat diperluas)**
Salah transfer, transaksi gagal namun saldo terpotong, duplicate charge, refund terlambat, transaksi tidak dikenali/dugaan fraud, kartu tertelan/rusak, klaim ditolak, tagihan tidak sesuai, layanan digital error, komplain terhadap petugas, lainnya.

**KB-SOP-CMP-006 — Hak eskalasi ke OJK**
Jika nasabah tidak puas dengan hasil penyelesaian atau SLA internal terlampaui, nasabah berhak mengeskalasikan pengaduan ke OJK melalui mekanisme fasilitasi penyelesaian pengaduan sektor jasa keuangan (lihat `11-referensi-regulasi.md`, KB-REG-002). AI dan human agent wajib menginformasikan hak ini kepada nasabah pada saat diperlukan.

## Skenario Flagship — Salah Transfer (KB-SOP-CMP-WT-01)

Skenario flagship yang menunjukkan kemampuan penuh platform dari percakapan hingga resolution.

1. Nasabah melaporkan salah transfer (salah nominal, salah nomor rekening tujuan, atau transfer ganda).
2. AI menangkap detail: waktu transaksi, nominal, channel, rekening pengirim dan tujuan.
3. AI memverifikasi identitas nasabah (Sensitive Request — step-up authentication).
4. AI meminta nomor referensi transaksi atau bukti pendukung (screenshot/struk) bila diperlukan.
5. AI memanggil Transaction API (get_transaction_status) untuk mencari dan memvalidasi transaksi terkait.
6. Complaint diklasifikasikan ke kategori "Salah Transfer" dengan severity berdasarkan nominal dan status dana (sudah/belum diklaim penerima).
7. CRM ticket dibuat otomatis (create_crm_ticket), data transaksi dan evidence dilampirkan (upload_evidence).
8. SLA dihitung sesuai severity (lihat `06-sla-escalation.md`, KB-SLA-001) dan dikomunikasikan ke nasabah.
9. Case dialihkan ke human agent (initiate_handoff) dengan context lengkap.
10. Human agent (atau Complaint Officer untuk kasus kompleks) menindaklanjuti sesuai SOP internal — termasuk menghubungi pihak bank penerima bila rekening tujuan ada di bank lain.
11. Nasabah memperoleh nomor tiket dan dapat memantau status kapan saja.

**Guardrail wajib (tidak boleh dilanggar oleh AI):**
- AI tidak membatalkan transfer secara sepihak.
- AI tidak menarik dana dari rekening penerima.
- AI tidak menjanjikan dana pasti kembali — pengembalian dana salah transfer bergantung pada persetujuan pemilik rekening penerima atau proses yang berwenang.
- Penyelesaian akhir mengikuti SOP internal dan proses manusia yang berwenang (Complaint Officer/Compliance), bukan keputusan otomatis AI.
