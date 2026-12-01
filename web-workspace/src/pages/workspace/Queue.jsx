import React, { useCallback, useEffect, useState } from 'react'
import { REASONS, SEVERITIES, req } from '../../api.js'
import { navigate } from '../../shared/navigation.js'
import { useForm } from '../../shared/useForm.js'
import { Card, Empty, Err, Json, RefreshBtn, Sev } from '../../shared/ui.jsx'

const REASON_LABELS = {
  CUSTOMER_REQUEST: 'Permintaan Nasabah',
  FRAUD_REPORT: 'Indikasi Penipuan / Fraud',
  HIGH_RISK_ACTION: 'Aksi Berisiko Tinggi',
  UNKNOWN_INTENT: 'Pertanyaan di Luar Cakupan AI',
  POLICY_ESCALATION: 'Eskalasi Kebijakan',
  NEGATIVE_SENTIMENT: 'Nasabah Membutuhkan Bantuan Khusus',
}

function formatWait(seconds) {
  const s = Math.max(0, Number(seconds || 0))
  if (s < 60) return `${s} dtk`
  const m = Math.floor(s / 60)
  const rem = s % 60
  if (m < 60) return `${m} mnt ${rem} dtk`
  const h = Math.floor(m / 60)
  return `${h} jam ${m % 60} mnt`
}

function labelReason(code) {
  return REASON_LABELS[code] || String(code || '-').replaceAll('_', ' ')
}

export default function Queue({ role }) {
  const [items, setItems] = useState([])
  const [e, setE] = useState(null)
  const [notice, setNotice] = useState(null)
  const [activeTab, setActiveTab] = useState('queue') // 'queue' | 'enqueue'
  const [sel, setSel] = useState(null)
  const [busy, setBusy] = useState('')
  const [filter, setFilter] = useState({ queue_id: '', skills: '' })
  const [f, setF, resetF] = useForm({
    conversation_id: '',
    reason_code: 'CUSTOMER_REQUEST',
    severity: 'MEDIUM',
    queue_id: 'Q-GENERAL',
    skill_tags: '',
    vulnerability_flag: false,
    package_complete: true,
  })
  const [t, setT, resetT] = useForm({ to_queue: 'Q-GENERAL', reason: '', note: '' })

  const load = useCallback(async () => {
    setE(null)
    try {
      const q = new URLSearchParams()
      if (filter.queue_id.trim()) q.set('queue_id', filter.queue_id.trim())
      if (filter.skills.trim()) q.set('skills', filter.skills.trim())
      const r = await req(`/v1/workspace/queue${q.toString() ? `?${q}` : ''}`, { role })
      setItems(r.items || [])
    } catch (err) {
      setE(err)
    }
  }, [role, filter.queue_id, filter.skills])

  useEffect(() => {
    load()
    const tmr = setInterval(load, 8000)
    return () => clearInterval(tmr)
  }, [load])

  const enqueue = async (ev) => {
    ev.preventDefault()
    if (!f.conversation_id.trim()) {
      setE({ message: 'ID Percakapan wajib diisi terlebih dahulu.' })
      return
    }
    setE(null)
    setNotice(null)
    setBusy('enqueue')
    try {
      const r = await req('/v1/workspace/queue/enqueue', {
        method: 'POST',
        role,
        body: {
          conversation_id: f.conversation_id.trim(),
          reason_code: f.reason_code,
          severity: f.severity,
          queue_id: f.queue_id.trim() || 'Q-GENERAL',
          skill_tags: f.skill_tags
            .split(',')
            .map((s) => s.trim())
            .filter(Boolean),
          vulnerability_flag: f.vulnerability_flag,
          package_complete: f.package_complete,
        },
      })
      setNotice({
        text: `Percakapan ${f.conversation_id.trim()} berhasil dimasukkan ke antrean ${f.queue_id.trim() || 'Q-GENERAL'}.`,
        raw: r,
      })
      resetF()
      setActiveTab('queue')
      await load()
    } catch (err) {
      setE(err)
    } finally {
      setBusy('')
    }
  }

  const accept = async (it) => {
    setE(null)
    setBusy(`accept-${it.handoff_id}`)
    try {
      await req(`/v1/workspace/handoffs/${it.handoff_id}/accept`, { method: 'POST', role, body: {} })
      setSel(null)
      navigate(`/agent/conversations?cid=${encodeURIComponent(it.conversation_id)}`)
    } catch (err) {
      setE(err)
      setBusy('')
    }
  }

  const transfer = async (ev) => {
    ev.preventDefault()
    if (!sel) return
    if (!t.note.trim()) {
      setE({ message: 'Catatan internal wajib diisi sebelum mengalihkan antrean.' })
      return
    }
    setE(null)
    setNotice(null)
    setBusy('transfer')
    try {
      const r = await req(`/v1/workspace/handoffs/${sel.handoff_id}/transfer`, {
        method: 'POST',
        role,
        body: {
          to_queue: t.to_queue.trim() || 'Q-GENERAL',
          reason: t.reason.trim() || 'Dialihkan ke tim spesialis',
          note: t.note.trim(),
        },
      })
      setNotice({
        text: `Antrean ${sel.conversation_id} berhasil dialihkan ke tim ${t.to_queue.trim() || 'Q-GENERAL'}.`,
        raw: r,
      })
      setSel(null)
      resetT()
      await load()
    } catch (err) {
      setE(err)
    } finally {
      setBusy('')
    }
  }

  const quickHandoff = async () => {
    if (!f.conversation_id.trim()) {
      setE({ message: 'Isi ID Percakapan terlebih dahulu untuk memeriksa paket handoff.' })
      return
    }
    setE(null)
    setNotice(null)
    setBusy('check')
    try {
      const r = await req('/v1/handoffs', {
        method: 'POST',
        role,
        body: { conversation_id: f.conversation_id.trim(), reason_code: f.reason_code, recent_turns: [] },
      })
      setNotice({
        text: `Pemeriksaan paket konteks untuk percakapan ${f.conversation_id.trim()} selesai.`,
        raw: r,
      })
    } catch (err) {
      setE(err)
    } finally {
      setBusy('')
    }
  }

  const highPriorityCount = items.filter((q) => ['HIGH', 'CRITICAL'].includes(String(q.severity || '').toUpperCase())).length
  const completeCount = items.filter((q) => q.package_complete).length
  const avgWait = items.length ? Math.round(items.reduce((acc, q) => acc + Number(q.wait_s || 0), 0) / items.length) : 0
  const hasFilter = Boolean(filter.queue_id.trim() || filter.skills.trim())

  return (
    <>
      <Err e={e} onClose={() => setE(null)} />

      {notice && (
        <div className="alert ok" style={{ marginBottom: 14 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
            <span>{notice.text}</span>
            <button type="button" className="btn sm" onClick={() => setNotice(null)}>
              Tutup
            </button>
          </div>
          {notice.raw && (
            <details style={{ marginTop: 8 }}>
              <summary style={{ cursor: 'pointer', fontSize: 11, color: 'var(--muted)' }}>
                Lihat Detail Teknis (JSON)
              </summary>
              <div style={{ marginTop: 6 }}>
                <Json data={notice.raw} />
              </div>
            </details>
          )}
        </div>
      )}

      {/* Ringkasan KPI Antrean */}
      <div className="grid g4">
        <Card>
          <div className="stat">
            <span className="v">{items.length}</span>
            <span className="l">Total Antrean Aktif</span>
            <span className="d">Pembaruan otomatis setiap 8 detik</span>
          </div>
        </Card>
        <Card>
          <div className="stat">
            <span className="v" style={{ color: highPriorityCount > 0 ? '#b42318' : 'inherit' }}>
              {highPriorityCount}
            </span>
            <span className="l">Prioritas Tinggi / Kritis</span>
            <span className="d">Perlu ditangani terlebih dahulu</span>
          </div>
        </Card>
        <Card>
          <div className="stat">
            <span className="v">{completeCount}/{items.length}</span>
            <span className="l">Paket Konteks Lengkap</span>
            <span className="d">Siap ditangani tanpa tanya ulang nasabah</span>
          </div>
        </Card>
        <Card>
          <div className="stat">
            <span className="v">{items.length ? formatWait(avgWait) : '—'}</span>
            <span className="l">Rata-rata Waktu Tunggu</span>
            <span className="d">Diurutkan otomatis dari prioritas tertinggi</span>
          </div>
        </Card>
      </div>

      {/* Navigasi Tab & Aksi */}
      <div className="approval-filter-bar mt" style={{ marginBottom: 16 }}>
        <div className="row" style={{ gap: 6 }}>
          <button
            type="button"
            className={`approval-pill ${activeTab === 'queue' ? 'active' : ''}`}
            onClick={() => setActiveTab('queue')}
          >
            Daftar Antrean Aktif ({items.length})
          </button>
          <button
            type="button"
            className={`approval-pill ${activeTab === 'enqueue' ? 'active' : ''}`}
            onClick={() => setActiveTab('enqueue')}
          >
            + Tambah Antrean Manual
          </button>
        </div>
        <RefreshBtn onRefresh={load} label="Muat Ulang" />
      </div>

      {activeTab === 'queue' && (
        <>
          <Card
            title={`Daftar Antrean Layanan (${items.length})`}
            sub='Klik "Tangani" untuk langsung membuka percakapan nasabah, atau klik "Alihkan" untuk memindahkan ke tim lain.'
          >
            <div className="row" style={{ gap: 8, flexWrap: 'wrap', marginBottom: 14 }}>
              <input
                placeholder="Cari Tim / Queue (cth: Q-GENERAL)"
                value={filter.queue_id}
                onChange={(ev) => setFilter({ ...filter, queue_id: ev.target.value })}
                style={{ width: 220 }}
                aria-label="Filter Tim Queue"
              />
              <input
                placeholder="Cari Keahlian (cth: chat, dispute)"
                value={filter.skills}
                onChange={(ev) => setFilter({ ...filter, skills: ev.target.value })}
                style={{ width: 220 }}
                aria-label="Filter Keahlian"
              />
              {hasFilter && (
                <button
                  type="button"
                  className="btn sm"
                  onClick={() => setFilter({ queue_id: '', skills: '' })}
                >
                  Reset Filter
                </button>
              )}
            </div>

            {!items.length ? (
              <Empty text="Antrean saat ini kosong — belum ada percakapan nasabah yang menunggu penanganan petugas." />
            ) : (
              <div style={{ overflowX: 'auto' }}>
                <table className="tbl">
                  <thead>
                    <tr>
                      <th>Percakapan</th>
                      <th>Alasan &amp; Ringkasan</th>
                      <th>Tingkat Risiko</th>
                      <th>Prioritas</th>
                      <th>Waktu Tunggu</th>
                      <th>Tim &amp; Kelengkapan</th>
                      <th>Tindakan</th>
                    </tr>
                  </thead>
                  <tbody>
                    {items.map((q) => {
                      const isSelected = sel?.handoff_id === q.handoff_id
                      const accepting = busy === `accept-${q.handoff_id}`
                      return (
                        <tr key={q.handoff_id} className={isSelected ? 'sel' : ''}>
                          <td>
                            <div><strong>{q.conversation_id}</strong></div>
                            <div style={{ fontSize: 11, color: 'var(--muted)' }}>{q.handoff_id}</div>
                          </td>
                          <td>
                            <div style={{ fontWeight: 600 }}>{labelReason(q.reason_code)}</div>
                            {q.intent_code && (
                              <div style={{ fontSize: 11, color: '#2563eb' }}>Topik: {q.intent_code}</div>
                            )}
                            {q.summary_snippet && (
                              <div
                                style={{
                                  fontSize: 11,
                                  color: 'var(--muted)',
                                  fontStyle: 'italic',
                                  maxWidth: 260,
                                  whiteSpace: 'nowrap',
                                  overflow: 'hidden',
                                  textOverflow: 'ellipsis',
                                }}
                                title={q.summary_snippet}
                              >
                                "{q.summary_snippet}"
                              </div>
                            )}
                          </td>
                          <td><Sev v={q.severity} /></td>
                          <td><strong>{q.priority_score}</strong></td>
                          <td>{formatWait(q.wait_s)}</td>
                          <td>
                            <div><strong>{q.queue_id}</strong></div>
                            <div style={{ marginTop: 4 }}>
                              {q.package_complete ? (
                                <span className="badge b-green">Paket Lengkap</span>
                              ) : (
                                <span className="badge b-amber">Paket Parsial</span>
                              )}
                            </div>
                          </td>
                          <td>
                            <div className="row" style={{ gap: 6, flexWrap: 'nowrap' }}>
                              <button
                                type="button"
                                className="btn sm primary"
                                style={{ whiteSpace: 'nowrap' }}
                                disabled={accepting}
                                onClick={() => accept(q)}
                              >
                                {accepting ? 'Membuka...' : 'Tangani'}
                              </button>
                              <button
                                type="button"
                                className="btn sm"
                                style={{ whiteSpace: 'nowrap' }}
                                onClick={() => {
                                  setSel(q)
                                  setT((o) => ({ ...o, to_queue: q.queue_id || 'Q-GENERAL' }))
                                }}
                              >
                                Alihkan
                              </button>
                            </div>
                          </td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          {/* Panel Alihkan ke Tim Lain (muncul hanya saat baris dipilih) */}
          {sel && (
            <Card
              title={`Alihkan Antrean: ${sel.conversation_id}`}
              sub="Pindahkan percakapan ini ke tim spesialis lain disertai catatan konteks untuk petugas penerima."
              className="mt"
            >
              <form className="form" onSubmit={transfer}>
                <div className="form2">
                  <label>
                    Tim Tujuan (Queue)
                    <input
                      value={t.to_queue}
                      onChange={setT('to_queue')}
                      placeholder="Contoh: Q-FRAUD atau Q-SPECIALIST"
                    />
                  </label>
                  <label>
                    Alasan Pengalihan
                    <input
                      value={t.reason}
                      onChange={setT('reason')}
                      placeholder="Contoh: Memerlukan verifikasi tim spesialis"
                    />
                  </label>
                </div>
                <label>
                  Catatan Internal untuk Petugas Penerima (Wajib)
                  <textarea
                    value={t.note}
                    onChange={setT('note')}
                    rows={2}
                    placeholder="Tuliskan ringkasan kendala nasabah dan langkah yang sudah dilakukan..."
                    required
                  />
                </label>
                <div className="row" style={{ gap: 8 }}>
                  <button type="submit" className="btn primary" disabled={busy === 'transfer'}>
                    {busy === 'transfer' ? 'Mengalihkan...' : 'Kirim Pengalihan'}
                  </button>
                  <button type="button" className="btn" onClick={() => setSel(null)}>
                    Batal
                  </button>
                </div>
              </form>
            </Card>
          )}
        </>
      )}

      {activeTab === 'enqueue' && (
        <Card
          title="Tambah Percakapan ke Antrean Secara Manual"
          sub="Gunakan formulir ini jika perlu memasukkan percakapan nasabah ke antrean petugas secara manual."
        >
          <form className="form" onSubmit={enqueue}>
            <label>
              ID Percakapan (Wajib)
              <input
                value={f.conversation_id}
                onChange={setF('conversation_id')}
                placeholder="Contoh: CNV-..."
                required
              />
            </label>
            <div className="form2">
              <label>
                Alasan Eskalasi
                <select value={f.reason_code} onChange={setF('reason_code')}>
                  {REASONS.map((r) => (
                    <option key={r} value={r}>
                      {labelReason(r)} ({r})
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Tingkat Risiko (Severity)
                <select value={f.severity} onChange={setF('severity')}>
                  {SEVERITIES.map((r) => (
                    <option key={r} value={r}>
                      {r}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <div className="form2">
              <label>
                Tim / Antrean Tujuan
                <input value={f.queue_id} onChange={setF('queue_id')} placeholder="Q-GENERAL" />
              </label>
              <label>
                Keahlian yang Dibutuhkan (opsional, pisahkan dengan koma)
                <input value={f.skill_tags} onChange={setF('skill_tags')} placeholder="Contoh: chat, id, dispute" />
              </label>
            </div>
            <label className="check">
              <input type="checkbox" checked={f.vulnerability_flag} onChange={setF('vulnerability_flag')} />
              Nasabah prioritas / rentan (otomatis tingkatkan bobot prioritas SLA)
            </label>
            <label className="check">
              <input type="checkbox" checked={f.package_complete} onChange={setF('package_complete')} />
              Paket informasi konteks percakapan sudah lengkap
            </label>
            <div className="row" style={{ gap: 8 }}>
              <button type="submit" className="btn primary" disabled={busy === 'enqueue'}>
                {busy === 'enqueue' ? 'Mendaftarkan...' : 'Masukkan ke Antrean'}
              </button>
              <button type="button" className="btn" disabled={busy === 'check'} onClick={quickHandoff}>
                {busy === 'check' ? 'Memeriksa...' : 'Cek Kelengkapan Paket'}
              </button>
            </div>
          </form>
        </Card>
      )}
    </>
  )
}
