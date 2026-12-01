# Knowledge Base — Nusantara Prima Bank (NPB)

*Dokumen pendukung Capstone Project 3: Enterprise Agentic AI Customer Service and Complaint Resolution Platform — V-TEKI × UKDW*

## 0. Catatan & Disclaimer

- **Nusantara Prima Bank (NPB)** adalah perusahaan fiktif, dibuat 100% untuk kebutuhan simulasi capstone. Tidak ada entitas, izin usaha, nasabah, atau data transaksi nyata yang digunakan.
- Seluruh kebijakan, SOP, limit transaksi, dan SLA pada dokumen ini **mengacu pada kerangka standar industri perbankan Indonesia** (ketentuan Bank Indonesia dan Otoritas Jasa Keuangan) sebagai referensi desain, bukan sebagai pernyataan kepatuhan hukum aktual suatu bank sungguhan.
- Referensi regulasi yang dipakai sebagai acuan desain antara lain: PBI Nomor 7/7/PBI/2005 tentang Penyelesaian Pengaduan Nasabah, POJK Nomor 22 Tahun 2023 tentang Pelindungan Konsumen dan Masyarakat di Sektor Jasa Keuangan (menggantikan POJK 6/POJK.07/2022), ketentuan Bank Indonesia mengenai BI-FAST/SKNBI/RTGS, dan UU Nomor 27 Tahun 2022 tentang Pelindungan Data Pribadi. Detail lengkap ada di file `11-referensi-regulasi.md`.
- Dokumen ini disusun agar setiap bagian dapat langsung dijadikan **knowledge article** yang di-retrieve oleh RAG (Retrieval-Augmented Generation) pada Agentic AI, sesuai struktur "Knowledge & RAG" pada dokumen capstone (FAQ, product information, T&C, service procedure, complaint-handling SOP, escalation matrix, SLA policy, internal agent guide, approved response template).

## 1. Profil Perusahaan (Sintetis)

| Atribut | Keterangan |
|---|---|
| Nama | PT Bank Nusantara Prima Tbk ("Nusantara Prima Bank" / NPB) |
| Jenis usaha | Bank Umum Swasta Nasional (simulasi) |
| Status pengawasan | Simulasi diawasi OJK & BI — tidak memiliki izin usaha nyata |
| Segmen | Individual (retail) dan merchant/UMKM |
| Layanan utama | Tabungan, giro, deposito, kartu debit/kredit, KPR, KTA, mobile banking, QRIS, transfer domestik |
| Channel service | Web chat, mobile-app chat, email, contact form, WhatsApp (simulator), live chat agent |
| Jam layanan AI | 24/7 untuk inquiry & FAQ |
| Jam layanan human agent | Senin–Jumat 08.00–20.00 WIB, Sabtu 08.00–14.00 WIB |
| Call center (simulasi) | 1500-XXX (fiktif) |

## 2. Struktur Metadata Knowledge Article

Setiap artikel pada knowledge base ini mengikuti skema metadata berikut agar dapat dikelola oleh Knowledge Management module dan digunakan RAG dengan citation:

| Field | Keterangan |
|---|---|
| Article ID | Kode unik, format KB-<KATEGORI>-<nomor> |
| Title | Judul artikel |
| Category | FAQ / Produk / SOP Inquiry / SOP Service Request / SOP Complaint / SLA & Escalation / Security / Privacy / Agent Guide / Response Template / Regulasi |
| Access Level | Public (tanpa login) / Customer (perlu autentikasi) / Internal (human agent) / Restricted (supervisor/compliance) |
| Version | Nomor versi artikel |
| Effective Date | Tanggal berlaku |
| Expiry Date | Tanggal artikel perlu direview ulang |
| Status | Draft / Approved / Expired |
| Source Reference | Acuan regulasi/kebijakan internal yang melandasi isi artikel |

AI **tidak boleh** mengambil artikel berstatus Draft atau Expired sebagai dasar jawaban kecuali ada otorisasi eksplisit dari Knowledge Manager.

## 3. Daftar Kategori & File

1. FAQ Umum — `01-faq.md`
2. Produk & Layanan — `02-produk-layanan.md`
3. SOP Inquiry — `03-sop-inquiry.md`
4. SOP Service Request — `04-sop-service-request.md`
5. SOP Complaint Handling (termasuk skenario Salah Transfer) — `05-sop-complaint.md`
6. Escalation Matrix & SLA Policy — `06-sla-escalation.md`
7. Keamanan & Otentikasi — `07-keamanan-otentikasi.md`
8. Privasi & Perlindungan Data Nasabah — `08-privasi-data.md`
9. Internal Agent Guide — `09-agent-guide.md`
10. Approved Response Template — `10-response-template.md`
11. Referensi Regulasi — `11-referensi-regulasi.md`
12. Governance & Maintenance Knowledge Base — `12-governance.md`
