import React, { useCallback, useEffect, useState } from 'react'
import { req } from '../../api.js'
import { Card, Empty, Err, Json, RefreshBtn } from '../../shared/ui.jsx'

function fmtTs(iso) {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? String(iso) : d.toLocaleString('id-ID')
}

export default function Audit({ role }) {
  const [corr, setCorr] = useState('')
  const [reason, setReason] = useState('Pemeriksaan kepatuhan operasional supervisor')
  const [trail, setTrail] = useState(null)
  const [recent, setRecent] = useState([])
  const [chain, setChain] = useState(null)
  const [busy, setBusy] = useState('')
  const [e, setE] = useState(null)

  const loadRecent = useCallback(async () => {
    setE(null)
    setBusy('recent')
    try {
      const [rec, ver] = await Promise.all([
        req('/v1/audit/recent?limit=30', { role }),
        req('/v1/audit/verify', { role }),
      ])
      setRecent(rec.items || [])
      setChain(ver)
    } catch (err) {
      setE(err)
    } finally {
      setBusy('')
    }
  }, [role])

  useEffect(() => {
    loadRecent()
  }, [loadRecent])

  const openTrail = async (targetCorr = corr) => {
    const cid = String(targetCorr || '').trim()
    if (!cid) return
    setE(null)
    setTrail(null)
    setBusy('trail')
    try {
      const qs = new URLSearchParams({ reason: reason.trim() || 'Pemeriksaan kepatuhan operasional' }).toString()
      const r = await req(`/v1/audit/trail/${encodeURIComponent(cid)}?${qs}`, { role })
      setCorr(cid)
      setTrail(r.trail || [])
    } catch (err) {
      setE(err)
    } finally {
      setBusy('')
    }
  }

  return (
    <>
      <Err e={e} onClose={() => setE(null)} />

      {chain && (
        <div className="grid g3">
          <Card>
            <div className="stat">
              <span className="v" style={{ color: chain.valid ? '#027a48' : '#b42318' }}>
                {chain.valid ? 'UTUH (VALID)' : 'TERINDIKASI RUSAK'}
              </span>
              <span className="l">Status Integritas Hash-Chain</span>
              <span className="d">
                {chain.valid
                  ? 'Seluruh catatan audit berantai tanpa modifikasi.'
                  : `Ketidaksesuaian pada ID: ${chain.broken_audit_id}`}
              </span>
            </div>
          </Card>
          <Card>
            <div className="stat">
              <span className="v">{recent.length}</span>
              <span className="l">Catatan Audit Terbaru</span>
              <span className="d">Menampilkan maksimal 30 kejadian terakhir</span>
            </div>
          </Card>
          <Card>
            <div className="stat">
              <span className="v">{chain.tenant_id}</span>
              <span className="l">Tenant Terverifikasi</span>
              <span className="d">Akses khusus peran supervisor (audit.read)</span>
            </div>
          </Card>
        </div>
      )}

      <Card
        title="Lacak Jejak Audit per Correlation ID"
        sub="Masukkan Correlation ID dan alasan pemeriksaan (minimal 8 karakter) untuk kepatuhan audit."
        className="mt"
      >
        <div className="form">
          <div className="form2">
            <label>
              Correlation ID
              <input
                value={corr}
                onChange={(ev) => setCorr(ev.target.value)}
                placeholder="Contoh: COR-..."
              />
            </label>
            <label>
              Alasan Pemeriksaan Audit (Wajib)
              <input
                value={reason}
                onChange={(ev) => setReason(ev.target.value)}
                placeholder="Minimal 8 karakter..."
              />
            </label>
          </div>
          <div className="row">
            <button type="button" className="btn primary" onClick={() => openTrail(corr)} disabled={busy === 'trail'}>
              {busy === 'trail' ? 'Melacak...' : 'Lacak Jejak Audit'}
            </button>
            <RefreshBtn
              onRefresh={loadRecent}
              label="Verifikasi Hash-Chain & Muat Ulang"
              loadingLabel="Memverifikasi..."
              doneLabel="Terverifikasi & Diperbarui"
              className="btn"
              disabled={busy === 'recent'}
            />
          </div>
        </div>
      </Card>

      {trail && (
        <Card title={`Hasil Pelacakan (${trail.length} Kejadian)`} className="mt">
          {!trail.length ? (
            <Empty text="Tidak ada riwayat kejadian untuk Correlation ID ini." />
          ) : (
            <ul className="timeline">
              {trail.map((t, i) => (
                <li key={t.audit_id || i}>
                  <b>{t.action || 'event'}</b> — <span>{t.object_type}/{t.object_id}</span> ({t.result || 'OK'})
                  <div className="t">
                    {fmtTs(t.occurred_at)} · Aktor: {t.actor_id} ({t.actor_type}) · Layanan: {t.source_component}
                  </div>
                </li>
              ))}
            </ul>
          )}
          <details className="mt">
            <summary style={{ cursor: 'pointer', fontSize: 12, color: 'var(--muted)' }}>
              Lihat Detail Teknis (JSON)
            </summary>
            <div style={{ marginTop: 8 }}>
              <Json data={trail} />
            </div>
          </details>
        </Card>
      )}

      <Card
        title="Riwayat Audit Terbaru"
        sub="Klik Correlation ID pada baris di bawah untuk langsung melacak rangkaian kejadian terkait."
        className="mt"
      >
        {recent.length === 0 ? (
          <Empty text="Belum ada catatan audit pada tenant ini." />
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table className="tbl">
              <thead>
                <tr>
                  <th>Waktu</th>
                  <th>Aksi</th>
                  <th>Objek</th>
                  <th>Aktor</th>
                  <th>Hasil</th>
                  <th>Correlation ID</th>
                </tr>
              </thead>
              <tbody>
                {recent.map((r) => (
                  <tr key={r.audit_id}>
                    <td>{fmtTs(r.occurred_at)}</td>
                    <td><strong>{r.action}</strong></td>
                    <td>{r.object_type}/{r.object_id}</td>
                    <td>{r.actor_id}</td>
                    <td>
                      <span className={`badge ${r.result === 'DENY' ? 'b-red' : 'b-blue'}`}>{r.result}</span>
                    </td>
                    <td>
                      <button
                        type="button"
                        className="btn sm"
                        onClick={() => openTrail(r.correlation_id)}
                      >
                        {r.correlation_id}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  )
}
