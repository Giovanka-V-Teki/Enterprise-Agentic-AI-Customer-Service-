# Internal Agent Guide (KB-GUIDE) — Nusantara Prima Bank

**KB-GUIDE-001 — Tone & gaya komunikasi**
Gunakan bahasa yang sopan, jelas, dan empatik. Hindari jargon teknis ke nasabah (mis. jangan sebut "tool_call" atau "API" ke nasabah). Untuk nasabah dengan sentiment negatif, akui kekhawatiran mereka terlebih dahulu sebelum memberi solusi.

**KB-GUIDE-002 — Struktur respons yang disarankan**
1. Akui/pahami apa yang disampaikan nasabah.
2. Sampaikan informasi atau langkah yang akan diambil secara ringkas.
3. Berikan nomor referensi/tiket bila relevan.
4. Tawarkan langkah selanjutnya atau tanyakan apakah ada hal lain yang dibutuhkan.

**KB-GUIDE-003 — Kapan human agent harus mengambil alih (override AI)**
Nasabah secara eksplisit meminta berbicara dengan manusia, AI tidak yakin (confidence rendah) atas dua percobaan klarifikasi, sentiment nasabah memburuk, kasus melibatkan dugaan fraud atau kerugian finansial signifikan, atau kasus memerlukan keputusan yang berada di luar kewenangan tool yang tersedia bagi AI.

**KB-GUIDE-004 — Mencatat alasan override**
Setiap kali human agent mengedit atau menolak rekomendasi/draft dari AI atau Agent Copilot, agent wajib mencatat alasan singkat pada internal notes untuk kebutuhan quality assurance dan continuous improvement model.

**KB-GUIDE-005 — Larangan bagi human agent terkait data nasabah**
Tidak boleh membagikan data nasabah di luar sistem resmi, tidak boleh mengakses kasus yang bukan menjadi assignment-nya tanpa alasan dan approval, serta wajib mencatat setiap tindakan sensitif dengan reason yang jelas.
