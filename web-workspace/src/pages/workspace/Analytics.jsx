import React, { useCallback, useEffect, useState } from 'react'
import { req } from '../../api.js'
import { Card, Empty, Err } from '../../shared/ui.jsx'

const WINDOWS = [
  { key: '7', label: '7 Hari Terakhir' },
  { key: '30', label: '30 Hari Terakhir' },
  { key: '90', label: '90 Hari Terakhir' },
  { key: 'all', label: 'Semua Waktu' },
]

function pct(ratio) {
  if (ratio === null || ratio === undefined) return '—'
  return `${Math.round(Number(ratio) * 100)}%`
}

export default function Analytics({ role }) {
  const [e, setE] = useState(null)
  const [d, setD] = useState(null)
  const [loading, setLoading] = useState(false)
  const [windowKey, setWindowKey] = useState('30')
  const [exporting, setExporting] = useState('')

  const buildQuery = useCallback(
    (extra = {}) => {
      const params = new URLSearchParams()
      if (windowKey !== 'all') params.set('days', windowKey)
      Object.entries(extra).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== '') params.set(k, String(v))
      })
      const qs = params.toString()
      return qs ? `?${qs}` : ''
    },
    [windowKey],
  )

  const load = useCallback(async () => {
    setE(null)
    setLoading(true)
    try {
      const overview = await req(`/v1/analytics/overview${buildQuery()}`, { role })
      setD(overview)
    } catch (err) {
      setE(err)
    } finally {
      setLoading(false)
    }
  }, [role, buildQuery])

  useEffect(() => {
    load()
  }, [load])

  const exportCsv = async (kind) => {
    setE(null)
    setExporting(kind)
    try {
      const text = await req(`/v1/analytics/export.csv${buildQuery({ kind })}`, { role, download: true })
      const a = document.createElement('a')
      a.href = URL.createObjectURL(new Blob([text], { type: 'text/csv;charset=utf-8' }))
      a.download = `eaics-${kind}-${windowKey === 'all' ? 'all' : `${windowKey}d`}.csv`
      a.click()
      URL.revokeObjectURL(a.href)
    } catch (err) {
      setE(err)
    } finally {
      setExporting('')
    }
  }

  const op = d?.operational
  const conv = d?.conversations
  const res = d?.resolution
  const ho = d?.handoff
  const qa = d?.qa
  const defs = d?.metric_definitions || []

  const treeRows = d?.driver_tree
    ? Object.entries(d.driver_tree).flatMap(([cat, subs]) =>
        Object.entries(subs).map(([sub, n]) => ({ cat, sub, n })),
      )
    : []

  const reasonRows = ho?.by_reason
    ? Object.entries(ho.by_reason).sort((a, b) => b[1] - a[1])
    : []

  const channelRows = conv?.by_channel
    ? Object.entries(conv.by_channel).sort((a, b) => b[1] - a[1])
    : []

  return (
    <>
      <Err e={e} onClose={() => setE(null)} />

      {/* Filter Periode & Ekspor */}
      <div className="approval-filter-bar" style={{ marginBottom: 16 }}>
        <div className="row" style={{ gap: 6 }}>
          {WINDOWS.map((w) => (
            <button
              key={w.key}
              type="button"
              className={`approval-pill ${windowKey === w.key ? 'active' : ''}`}
              onClick={() => setWindowKey(w.key)}
            >
              {w.label}
            </button>
          ))}
        </div>
        <div className="row" style={{ gap: 6 }}>
          <button type="button" className="btn sm" onClick={load} disabled={loading}>
            {loading ? 'Memuat...' : 'Muat Ulang'}
          </button>
          <button type="button" className="btn sm" onClick={() => exportCsv('cases')} disabled={!!exporting}>
            {exporting === 'cases' ? 'Mengekspor...' : 'Export CSV Kasus'}
          </button>
          <button type="button" className="btn sm" onClick={() => exportCsv('handoffs')} disabled={!!exporting}>
            {exporting === 'handoffs' ? 'Mengekspor...' : 'Export CSV Handoff'}
          </button>
          <button type="button" className="btn sm" onClick={() => exportCsv('conversations')} disabled={!!exporting}>
            {exporting === 'conversations' ? 'Mengekspor...' : 'Export CSV Percakapan'}
          </button>
          <button type="button" className="btn sm primary" onClick={() => exportCsv('summary')} disabled={!!exporting}>
            {exporting === 'summary' ? 'Mengekspor...' : 'Export Ringkasan KPI'}
          </button>
        </div>
      </div>

      {!d ? (
        <Card>
          <Empty text="Memuat laporan metrik manajemen..." />
        </Card>
      ) : (
        <>
          {/* Ringkasan KPI Utama */}
          <div className="grid g4">
            <Card>
              <div className="stat">
                <span className="v">{op.cases_total}</span>
                <span className="l">Total Kasus Komplain</span>
                <span className="d">Aktif: {op.open_cases} · Tiket: {op.tickets_total}</span>
              </div>
            </Card>
            <Card>
              <div className="stat">
                <span className="v">{pct(op.sla_attainment_ratio)}</span>
                <span className="l">Ketercapaian SLA</span>
                <span className="d">
                  {op.sla_started > 0
                    ? `Dari ${op.sla_started} SLA (${op.sla_breached} terlambat)`
                    : 'Belum ada data SLA pada periode ini'}
                </span>
              </div>
            </Card>
            <Card>
              <div className="stat">
                <span className="v">{pct(conv.ai_containment_rate)}</span>
                <span className="l">Penanganan Mandiri AI</span>
                <span className="d">
                  {conv.total > 0
                    ? `${conv.ai_contained} dari ${conv.total} percakapan tanpa handoff`
                    : 'Belum ada percakapan pada periode ini'}
                </span>
              </div>
            </Card>
            <Card>
              <div className="stat">
                <span className="v">
                  {qa.avg_total !== null && qa.avg_total !== undefined ? qa.avg_total : '—'}
                  {qa.avg_total !== null && qa.avg_total !== undefined && (
                    <small style={{ fontSize: 13, color: 'var(--muted)' }}>/{qa.max_total || 80}</small>
                  )}
                </span>
                <span className="l">Rata-rata Skor QA</span>
                <span className="d">
                  {qa.n > 0 ? `Dari ${qa.n} review tersimpan` : 'Belum ada review QA pada periode ini'}
                </span>
              </div>
            </Card>
          </div>

          {/* Baris Kedua: Resolusi & Handoff + Kanal Percakapan */}
          <div className="split mt">
            <Card
              title="Penanganan AI & Distribusi Kanal"
              sub="Perbandingan percakapan yang diselesaikan AI secara mandiri vs dialihkan ke agen."
            >
              <div className="grid g3" style={{ marginBottom: 12 }}>
                <div style={{ padding: '10px 12px', borderRadius: 8, border: '1px solid var(--border)' }}>
                  <div style={{ fontSize: 12, color: 'var(--muted)' }}>Total Percakapan</div>
                  <div style={{ fontSize: 20, fontWeight: 700 }}>{conv.total}</div>
                </div>
                <div style={{ padding: '10px 12px', borderRadius: 8, border: '1px solid var(--border)' }}>
                  <div style={{ fontSize: 12, color: 'var(--muted)' }}>Selesai oleh AI</div>
                  <div style={{ fontSize: 20, fontWeight: 700, color: '#027a48' }}>{conv.ai_contained}</div>
                </div>
                <div style={{ padding: '10px 12px', borderRadius: 8, border: '1px solid var(--border)' }}>
                  <div style={{ fontSize: 12, color: 'var(--muted)' }}>Dialihkan ke Agen</div>
                  <div style={{ fontSize: 20, fontWeight: 700, color: '#b54708' }}>{conv.handed_off}</div>
                </div>
              </div>
              {channelRows.length === 0 ? (
                <Empty text="Belum ada data kanal percakapan pada periode ini." />
              ) : (
                <table className="tbl">
                  <thead>
                    <tr>
                      <th>Kanal Masuk</th>
                      <th>Jumlah Percakapan</th>
                    </tr>
                  </thead>
                  <tbody>
                    {channelRows.map(([ch, count]) => (
                      <tr key={ch}>
                        <td><strong>{ch}</strong></td>
                        <td>{count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Card>

            <Card
              title="Alasan Eskalasi Handoff & Resolusi"
              sub={`Kelengkapan paket handoff: ${pct(ho.complete_rate)} (${ho.complete_count}/${ho.total}) · Reopen Rate: ${pct(res.reopen_rate)} (${res.reopen_count}/${res.closed} kasus ditutup)`}
            >
              {reasonRows.length === 0 ? (
                <Empty text="Belum ada eskalasi handoff pada periode ini." />
              ) : (
                <table className="tbl">
                  <thead>
                    <tr>
                      <th>Alasan Handoff</th>
                      <th>Jumlah</th>
                      <th>Porsi</th>
                    </tr>
                  </thead>
                  <tbody>
                    {reasonRows.map(([reason, count]) => (
                      <tr key={reason}>
                        <td><strong>{reason}</strong></td>
                        <td>{count}</td>
                        <td>{ho.total > 0 ? `${Math.round((count / ho.total) * 100)}%` : '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Card>
          </div>

          {/* Driver Tree */}
          <Card
            title="Driver Tree Klasifikasi Masalah"
            sub="Distribusi kategori dan sub-kategori keluhan nasabah pada periode terpilih."
            className="mt"
          >
            <div style={{ overflowX: 'auto' }}>
              <table className="tbl">
                <thead>
                  <tr>
                    <th>Kategori Masalah</th>
                    <th>Sub-Kategori</th>
                    <th>Volume Keluhan</th>
                  </tr>
                </thead>
                <tbody>
                  {treeRows.map((r, i) => (
                    <tr key={`${r.cat}-${r.sub}-${i}`}>
                      <td><strong>{r.cat}</strong></td>
                      <td>{r.sub}</td>
                      <td><strong>{r.n}</strong></td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!treeRows.length && <Empty text="Belum ada data distribusi masalah pada periode ini." />}
            </div>
          </Card>

          {/* Definisi & Sumber Metrik (Audit) */}
          {defs.length > 0 && (
            <details className="mt" style={{ fontSize: 12, color: 'var(--muted)' }}>
              <summary style={{ cursor: 'pointer', fontWeight: 600 }}>
                Definisi, Denominator &amp; Sumber Data Metrik (Audit)
              </summary>
              <Card className="mt">
                <div style={{ overflowX: 'auto' }}>
                  <table className="tbl">
                    <thead>
                      <tr>
                        <th>Metrik</th>
                        <th>Rumus</th>
                        <th>Denominator</th>
                        <th>Sumber Tabel</th>
                        <th>Periode</th>
                      </tr>
                    </thead>
                    <tbody>
                      {defs.map((item) => (
                        <tr key={item.metric}>
                          <td><strong>{item.label}</strong> (<code>{item.metric}</code>)</td>
                          <td><code>{item.formula}</code></td>
                          <td>{item.denominator}</td>
                          <td><code>{item.source}</code></td>
                          <td>{item.time_range}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </Card>
            </details>
          )}
        </>
      )}
    </>
  )
}
