import React, { useCallback, useEffect, useState } from 'react'
import { req, SEVERITIES } from '../../api.js'
import { Card, Err, Json } from '../../shared/ui.jsx'
import { useForm } from '../../shared/useForm.js'

function fmtTime(val) {
  if (!val) return '-'
  const d = new Date(val)
  return Number.isNaN(d.getTime()) ? String(val) : d.toLocaleString('id-ID')
}

function OperationResult({ out, onClose }) {
  if (!out) return null
  const { kind, data, ranAt } = out
  const timeStr = ranAt ? ranAt.toLocaleTimeString('id-ID') : ''

  let title = 'Hasil Operasi'
  let summary = 'Operasi berhasil dijalankan.'
  let metrics = []
  let detailsList = []

  if (kind === 'tick') {
    title = 'Hasil Pemeriksaan SLA'
    const atRisk = Number(data?.at_risk ?? 0)
    const breached = Number(data?.breached ?? 0)
    const escalated = Array.isArray(data?.escalated) ? data.escalated : []
    summary =
      atRisk === 0 && breached === 0 && escalated.length === 0
        ? `Pemeriksaan selesai (${timeStr}). Tidak ada kasus baru yang mendekati atau melewati batas SLA.`
        : `Pemeriksaan selesai (${timeStr}). Ditemukan ${atRisk} kasus mendekati batas waktu, ${breached} kasus melewati batas SLA, dan ${escalated.length} eskalasi baru dibuat untuk Supervisor.`
    metrics = [
      { label: 'Mendekati Batas (At Risk)', value: atRisk, color: atRisk > 0 ? '#b54708' : '#027a48' },
      { label: 'Melewati Batas (Breached)', value: breached, color: breached > 0 ? '#b42318' : '#027a48' },
      { label: 'Eskalasi Baru Dibuat', value: escalated.length, color: escalated.length > 0 ? '#1d4ed8' : 'var(--text-primary)' },
    ]
    detailsList = escalated
  } else if (kind === 'calc') {
    title = 'Hasil Perhitungan Batas SLA'
    summary = `Simulasi jadwal SLA berhasil dihitung (${timeStr}) dengan memperhitungkan jam kerja operasional.`
    metrics = [
      { label: 'Batas Respon Awal', value: fmtTime(data?.first_response_due_at), color: 'var(--text-primary)' },
      { label: 'Batas Penyelesaian', value: fmtTime(data?.resolution_due_at), color: '#b54708' },
      { label: 'Versi Aturan SLA', value: data?.sla_config_version || data?.config_version || 'Standar', color: 'var(--text-secondary)' },
    ]
  } else if (kind === 'drain') {
    title = 'Hasil Pengiriman Antrean Notifikasi (Outbox)'
    const sent = Number(data?.sent ?? data?.processed ?? 0)
    const failed = Number(data?.failed ?? 0)
    summary =
      sent === 0 && failed === 0
        ? `Pemeriksaan outbox selesai (${timeStr}). Tidak ada antrean notifikasi yang perlu dikirim saat ini.`
        : `Pengiriman outbox selesai (${timeStr}). ${sent} notifikasi berhasil diproses${failed > 0 ? `, ${failed} gagal` : ''}.`
    metrics = [
      { label: 'Berhasil Diproses', value: sent, color: '#027a48' },
      { label: 'Gagal', value: failed, color: failed > 0 ? '#b42318' : 'var(--text-secondary)' },
    ]
  } else if (kind === 'notify') {
    title = 'Hasil Pengiriman Notifikasi Langsung'
    const status = data?.status || data?.state || 'TERKIRIM'
    summary = `Notifikasi ke ${data?.target || '-'} melalui ${data?.channel || '-'} berhasil diproses (${timeStr}).`
    metrics = [
      { label: 'Status', value: status, color: '#027a48' },
      { label: 'Kanal', value: data?.channel || '-', color: 'var(--text-primary)' },
      { label: 'ID Notifikasi', value: data?.notification_id || data?.id || '-', color: 'var(--text-secondary)' },
    ]
  }

  return (
    <Card title={title} className="mt">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12, marginBottom: 12 }}>
        <p style={{ margin: 0, fontSize: '0.925rem', lineHeight: 1.5 }}>{summary}</p>
        <button className="btn sm" onClick={onClose}>Tutup</button>
      </div>

      {metrics.length > 0 && (
        <div className="grid g3" style={{ marginBottom: detailsList.length > 0 ? 12 : 8 }}>
          {metrics.map((m) => (
            <div
              key={m.label}
              style={{
                padding: '10px 12px',
                borderRadius: 8,
                border: '1px solid var(--border)',
                background: 'var(--bg-subtle, #f8fafc)',
              }}
            >
              <div style={{ fontSize: '0.78rem', color: 'var(--text-secondary)', marginBottom: 4 }}>{m.label}</div>
              <div style={{ fontSize: '1.05rem', fontWeight: 700, color: m.color }}>{m.value}</div>
            </div>
          ))}
        </div>
      )}

      {detailsList.length > 0 && (
        <div style={{ marginBottom: 10 }}>
          <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', marginBottom: 6 }}>
            ID Eskalasi yang Dibuat ({detailsList.length}):
          </div>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
            {detailsList.map((id) => (
              <span
                key={id}
                style={{
                  background: '#eff6ff',
                  color: '#1d4ed8',
                  border: '1px solid #bfdbfe',
                  padding: '3px 8px',
                  borderRadius: 6,
                  fontSize: '0.8rem',
                  fontWeight: 600,
                }}
              >
                {id}
              </span>
            ))}
          </div>
        </div>
      )}

      <details style={{ marginTop: 8 }}>
        <summary style={{ cursor: 'pointer', fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
          Lihat Detail Teknis (JSON)
        </summary>
        <div style={{ marginTop: 8 }}>
          <Json data={data} />
        </div>
      </details>
    </Card>
  )
}

export function SLA({ role }) {
  const [e, setE] = useState(null)
  const [out, setOut] = useState(null)
  const [busy, setBusy] = useState('')
  const [st, setSt] = useState(null)
  const [records, setRecords] = useState([])
  const [loadingRecords, setLoadingRecords] = useState(false)
  const [f, setF] = useForm({ object_type: 'CASE', category: 'TRANSACTION_DISPUTE', severity: 'HIGH', created_at: '2026-03-06T09:30:00+00:00' })
  const [nt, setNt] = useForm({ channel: 'REGISTERED_EMAIL', target: 'nasabah@example.test' })

  const loadSlaData = useCallback(async () => {
    try { setSt(await req('/internal/outbox-status', { role })) } catch { /* abaikan */ }
    setLoadingRecords(true)
    try {
      const rList = await req('/v1/workspace/sla/records', { role })
      setRecords(Array.isArray(rList?.items) ? rList.items : [])
    } catch {
      // ignore
    } finally {
      setLoadingRecords(false)
    }
  }, [role])

  useEffect(() => { loadSlaData() }, [loadSlaData])

  const runOp = async (kind, fn, refresh = false) => {
    setE(null)
    setBusy(kind)
    try {
      const data = await fn()
      setOut({ kind, data, ranAt: new Date() })
      if (refresh) loadSlaData()
    } catch (err) {
      setE(err)
    } finally {
      setBusy('')
    }
  }

  const calc = () => runOp('calc', () => req('/v1/sla/calculate', { method: 'POST', role, body: f }))
  const tick = () => runOp('tick', () => req('/internal/sla-tick', { method: 'POST', role }), true)
  const drain = () => runOp('drain', () => req('/internal/outbox-drain', { method: 'POST', role }), true)
  const notify = () => runOp('notify', () => req('/v1/notifications', { method: 'POST', role, body: { ...nt } }))

  return (
    <>
      <Err e={e} onClose={() => setE(null)} />
      {st && (
        <div className="grid g3">
          <Card><div className="stat"><span className="v">{records.filter(r => r.is_breached).length}</span><span className="l" style={{ color: '#b42318' }}>SLA Terlanggar (Breached)</span></div></Card>
          <Card><div className="stat"><span className="v">{records.filter(r => r.is_at_risk).length}</span><span className="l" style={{ color: '#b54708' }}>Mendekati Batas (At-Risk &lt; 2 Jam)</span></div></Card>
          <Card><div className="stat"><span className="v">{st.pending}</span><span className="l">Notifikasi Outbox Pending</span></div></Card>
        </div>
      )}

      {/* Live SLA Records Table */}
      <Card title="Monitoring Komitmen Waktu Layanan (Live SLA Tracking)" sub="Pemantauan tenggat waktu respon awal dan penyelesaian tiket/kasus nasabah." wide className="mt">
        <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: 10 }}>
          <button className="btn sm" onClick={loadSlaData} disabled={loadingRecords}>
            {loadingRecords ? 'Memuat...' : '↻ Segarkan SLA'}
          </button>
        </div>
        {records.length === 0 ? (
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.875rem' }}>Belum ada catatan SLA aktif.</p>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', textAlign: 'left', fontSize: '0.875rem' }}>
              <thead>
                <tr style={{ borderBottom: '2px solid var(--border)', color: 'var(--text-secondary)' }}>
                  <th style={{ padding: '8px' }}>ID Objek</th>
                  <th style={{ padding: '8px' }}>Tipe</th>
                  <th style={{ padding: '8px' }}>Status SLA</th>
                  <th style={{ padding: '8px' }}>Mulai Masuk</th>
                  <th style={{ padding: '8px' }}>Batas Penyelesaian</th>
                  <th style={{ padding: '8px' }}>Sisa Waktu</th>
                </tr>
              </thead>
              <tbody>
                {records.map((r) => (
                  <tr key={r.sla_id} style={{ borderBottom: '1px solid var(--border)' }}>
                    <td style={{ padding: '8px', fontWeight: 600 }}>{r.object_id}</td>
                    <td style={{ padding: '8px' }}>{r.object_type}</td>
                    <td style={{ padding: '8px' }}>
                      {r.is_breached ? (
                        <span style={{ background: '#fef3f2', color: '#b42318', padding: '3px 8px', borderRadius: 4, fontWeight: 600 }}>
                          BREACHED (Terlambat)
                        </span>
                      ) : r.is_at_risk ? (
                        <span style={{ background: '#fffaeb', color: '#b54708', padding: '3px 8px', borderRadius: 4, fontWeight: 600 }}>
                          AT RISK (&lt; 2 Jam)
                        </span>
                      ) : r.state === 'MET' ? (
                        <span style={{ background: '#ecfdf3', color: '#027a48', padding: '3px 8px', borderRadius: 4 }}>
                          TERPENUHI (MET)
                        </span>
                      ) : (
                        <span style={{ background: '#f2f4f7', color: 'var(--text-primary)', padding: '3px 8px', borderRadius: 4 }}>
                          {r.state}
                        </span>
                      )}
                    </td>
                    <td style={{ padding: '8px', color: 'var(--text-secondary)' }}>
                      {r.started_at ? new Date(r.started_at).toLocaleString('id-ID') : '-'}
                    </td>
                    <td style={{ padding: '8px', color: 'var(--text-secondary)' }}>
                      {r.resolution_due_at ? new Date(r.resolution_due_at).toLocaleString('id-ID') : '-'}
                    </td>
                    <td style={{ padding: '8px', fontWeight: 600 }}>
                      {r.state === 'MET' ? '-' : r.is_breached ? (
                        <span style={{ color: '#b42318' }}>Terlambat {Math.abs(r.remaining_minutes)} mnt</span>
                      ) : (
                        <span style={{ color: '#027a48' }}>{Math.floor(r.remaining_minutes / 60)}j {r.remaining_minutes % 60}m</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <OperationResult out={out} onClose={() => setOut(null)} />
      <div className="grid g3 mt">
        <Card title="Hitung Batas SLA" sub="Kalkulasi jam kerja operasional; Jumat sore → Senin.">
          <div className="form">
            <div className="form2">
              <label>Objek Layanan<select value={f.object_type} onChange={setF('object_type')}><option>CASE</option><option>TICKET</option></select></label>
              <label>Severity<select value={f.severity} onChange={setF('severity')}>{SEVERITIES.map((o) => <option key={o}>{o}</option>)}</select></label>
            </div>
            <label>Kategori Masalah<input value={f.category} onChange={setF('category')} placeholder="TRANSACTION_DISPUTE" /></label>
            <label>Waktu Masuk (ISO Timestamp)<input value={f.created_at} onChange={setF('created_at')} /></label>
            <div className="row"><button className="btn primary" onClick={calc} disabled={busy === 'calc'}>{busy === 'calc' ? 'Menghitung...' : 'Hitung Batas Waktu SLA'}</button></div>
          </div>
        </Card>
        <Card title="Pemantauan SLA & Outbox" sub="Pemeriksaan status keterlambatan (Breach) dan pengiriman notifikasi.">
          <div className="row">
            <button className="btn primary" onClick={tick} disabled={busy === 'tick'}>{busy === 'tick' ? 'Memeriksa...' : 'Jalankan Pemeriksaan SLA'}</button>
            <button className="btn" onClick={drain} disabled={busy === 'drain'}>{busy === 'drain' ? 'Mengirim...' : 'Kirim Antrean Notifikasi'}</button>
            <button className="btn sm" onClick={loadSlaData} disabled={loadingRecords}>Cek Status Outbox</button>
          </div>
        </Card>
        <Card title="Kirim Notifikasi Langsung" sub="Pengiriman pesan ke kanal resmi terdaftar nasabah.">
          <div className="form">
            <label>Kanal Notifikasi<select value={nt.channel} onChange={setNt('channel')}>{['REGISTERED_EMAIL', 'REGISTERED_SMS', 'REGISTERED_PUSH', 'REGISTERED_WHATSAPP'].map((o) => <option key={o}>{o}</option>)}</select></label>
            <label>Tujuan Kontak<input value={nt.target} onChange={setNt('target')} placeholder="nasabah@example.test" /></label>
            <div className="row"><button className="btn primary" onClick={notify} disabled={busy === 'notify'}>{busy === 'notify' ? 'Mengirim...' : 'Kirim Notifikasi'}</button></div>
          </div>
        </Card>
      </div>
    </>
  )
}

export default SLA
