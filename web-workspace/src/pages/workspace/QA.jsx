import React, { useCallback, useEffect, useState } from 'react'
import { ApiError, QA_AUTO_FAIL, QA_FIELDS, QA_FINDING_TYPES, SEVERITIES, req } from '../../api.js'
import { useForm } from '../../shared/useForm.js'
import { Card, Empty, Err, Sev, StateBadge } from '../../shared/ui.jsx'

const DEFAULT_SCORES = {
  identitas: 8,
  sitasi: 8,
  klasifikasi: 8,
  tool: 8,
  bukti: 8,
  komunikasi: 8,
  komitmen: 8,
  penutupan: 8,
}

function formatTs(iso) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString('id-ID', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

export default function QA({ role }) {
  const [e, setE] = useState(null)
  const [notice, setNotice] = useState(null)
  const [activeTab, setActiveTab] = useState('evaluate') // 'evaluate' | 'reviews' | 'findings'
  const [sum, setSum] = useState(null)
  const [queue, setQueue] = useState([])
  const [reviews, setReviews] = useState([])
  const [findings, setFindings] = useState([])
  const [findingFilter, setFindingFilter] = useState('ALL')
  const [sampledIds, setSampledIds] = useState([])
  const [seed, setSeed] = useState(42)
  const [busy, setBusy] = useState('')

  // Selected case & evidence provenance state
  const [selectedCaseId, setSelectedCaseId] = useState('')
  const [evidence, setEvidence] = useState(null)
  const [citedMessageIds, setCitedMessageIds] = useState([])
  const [evidenceNote, setEvidenceNote] = useState('')
  const [autoFail, setAutoFail] = useState('')
  const [reviewNotes, setReviewNotes] = useState('')
  const [scores, setScores] = useState(DEFAULT_SCORES)

  // Finding form state
  const [fo, setFo, resetFo] = useForm({ review_id: '', type: 'individual_coaching', severity: 'MEDIUM', description: '' })

  const loadWorkspace = useCallback(async () => {
    setE(null)
    try {
      const [s, q, r, f] = await Promise.all([
        req('/v1/qa/summary', { role }),
        req('/v1/qa/queue', { role }),
        req('/v1/qa/reviews', { role }),
        req(`/v1/qa/findings${findingFilter !== 'ALL' ? `?status=${encodeURIComponent(findingFilter)}` : ''}`, { role }),
      ])
      setSum(s)
      setQueue(q.items || [])
      setReviews(r.items || [])
      setFindings(f.items || [])
    } catch (err) {
      setE(err)
    }
  }, [role, findingFilter])

  useEffect(() => {
    loadWorkspace()
  }, [loadWorkspace])

  const openEvidence = async (caseId) => {
    setE(null)
    setNotice(null)
    setSelectedCaseId(caseId)
    setCitedMessageIds([])
    setEvidenceNote('')
    setAutoFail('')
    setReviewNotes('')
    setScores(DEFAULT_SCORES)
    setBusy('evidence')
    try {
      const bundle = await req(`/v1/qa/items/${encodeURIComponent(caseId)}/evidence`, { role })
      setEvidence(bundle)
    } catch (err) {
      setE(err)
    } finally {
      setBusy('')
    }
  }

  const toggleMessageCitation = (msgId) => {
    setCitedMessageIds((prev) =>
      prev.includes(msgId) ? prev.filter((id) => id !== msgId) : [...prev, msgId]
    )
  }

  const drawSample = async () => {
    setE(null)
    setNotice(null)
    setBusy('sample')
    try {
      const r = await req('/v1/qa/sample', { method: 'POST', role, body: { seed: Number(seed) } })
      setSampledIds(r.selected_ids || [])
      setNotice(`Sampel ${r.sample_run_id} ditarik (metode ${r.method}, seed=${r.seed}): ${r.selected_count} item terpilih dari populasi ${r.population_size} kasus.`)
      await loadWorkspace()
    } catch (err) {
      setE(err)
    } finally {
      setBusy('')
    }
  }

  const submitReview = async () => {
    if (!selectedCaseId) {
      setE(new ApiError(400, 'VALIDATION', 'Pilih kasus dari antrean terlebih dahulu.'))
      return
    }
    setE(null)
    setNotice(null)
    setBusy('review')
    try {
      const cleanScores = Object.fromEntries(Object.entries(scores).map(([k, v]) => [k, Number(v)]))
      const r = await req('/v1/qa/reviews', {
        method: 'POST',
        role,
        body: {
          item_id: selectedCaseId,
          scores: cleanScores,
          ...(autoFail ? { auto_fail: autoFail } : {}),
          evidence_refs: { message_ids: citedMessageIds, notes: evidenceNote.trim() },
          notes: reviewNotes.trim(),
        },
      })
      setNotice(`Review ${r.review_id} tersimpan (${r.status} · skor ${r.total}/${r.max_total}, ${citedMessageIds.length} bukti pesan tertaut).`)
      await Promise.all([loadWorkspace(), openEvidence(selectedCaseId)])
    } catch (err) {
      setE(err)
    } finally {
      setBusy('')
    }
  }

  const submitFinding = async () => {
    setE(null)
    setNotice(null)
    if (!fo.review_id.trim() || !fo.description.trim()) {
      setE(new ApiError(400, 'VALIDATION', 'Review ID dan deskripsi temuan wajib diisi.'))
      return
    }
    setBusy('finding')
    try {
      const r = await req('/v1/qa/findings', {
        method: 'POST',
        role,
        body: { review_id: fo.review_id.trim(), type: fo.type, severity: fo.severity, description: fo.description.trim() },
      })
      setNotice(`Temuan ${r.finding_id} dicatat dan diarahkan ke ${r.routed_to}.`)
      resetFo()
      await loadWorkspace()
    } catch (err) {
      setE(err)
    } finally {
      setBusy('')
    }
  }

  const updateFindingStatus = async (findingId, nextStatus) => {
    setE(null)
    setNotice(null)
    setBusy(`upd-${findingId}`)
    try {
      await req(`/v1/qa/findings/${encodeURIComponent(findingId)}`, {
        method: 'PATCH',
        role,
        body: { status: nextStatus, resolution_note: `Status diperbarui ke ${nextStatus}` },
      })
      setNotice(`Status temuan ${findingId} diperbarui ke ${nextStatus}.`)
      await loadWorkspace()
    } catch (err) {
      setE(err)
    } finally {
      setBusy('')
    }
  }

  return (
    <>
      <Err e={e} onClose={() => setE(null)} />
      {notice && <p className="alert ok">{notice}</p>}

      {sum && (
        <div className="grid g4">
          <Card>
            <div className="stat">
              <span className="v">{sum.n}</span>
              <span className="l">Total Review QA</span>
              <span className="d">Cakupan: {sum.reviewed_cases}/{sum.eligible_cases} kasus layak ({Math.round((sum.coverage_ratio || 0) * 100)}%)</span>
            </div>
          </Card>
          <Card>
            <div className="stat">
              <span className="v">{sum.avg_total}<small style={{ fontSize: 13, color: 'var(--muted)' }}>/{sum.max_total || 80}</small></span>
              <span className="l">Rata-rata Skor</span>
              <span className="d">Dari {sum.n} review tersimpan</span>
            </div>
          </Card>
          <Card>
            <div className="stat">
              <span className="v">{Math.round((sum.auto_fail_rate || 0) * 100)}%</span>
              <span className="l">Tingkat Auto-Fail</span>
              <span className="d">Pelanggaran berat (PII, tanpa sumber, aksi terlarang)</span>
            </div>
          </Card>
          <Card>
            <div className="stat">
              <span className="v">{sum.open_findings || 0}</span>
              <span className="l">Temuan Aktif</span>
              <span className="d">Perlu tindak lanjut (Terbuka / Diproses)</span>
            </div>
          </Card>
        </div>
      )}

      {sum?.definitions && (
        <details className="mt" style={{ fontSize: 12, color: 'var(--muted)' }}>
          <summary style={{ cursor: 'pointer', fontWeight: 600 }}>Info Cara Perhitungan Metrik (Detail Teknis)</summary>
          <p className="alert info" style={{ fontSize: 11, marginTop: 6 }}>
            <strong>Definisi &amp; Sumber Metrik:</strong> {sum.definitions.source} · <code>avg_total</code>: {sum.definitions.avg_total} · <code>coverage_ratio</code>: {sum.definitions.coverage_ratio}.
          </p>
        </details>
      )}

      <div className="approval-filter-bar mt" style={{ marginBottom: 16 }}>
        <div className="row">
          <button type="button" className={`approval-pill ${activeTab === 'evaluate' ? 'active' : ''}`} onClick={() => setActiveTab('evaluate')}>
            Antrean &amp; Evaluasi Bukti ({queue.length})
          </button>
          <button type="button" className={`approval-pill ${activeTab === 'reviews' ? 'active' : ''}`} onClick={() => setActiveTab('reviews')}>
            Riwayat Review ({reviews.length})
          </button>
          <button type="button" className={`approval-pill ${activeTab === 'findings' ? 'active' : ''}`} onClick={() => setActiveTab('findings')}>
            Temuan &amp; Tindak Lanjut ({findings.length})
          </button>
        </div>
        <div className="row" style={{ alignItems: 'center', gap: 8 }}>
          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12, color: 'var(--muted)', margin: 0 }}>
            <span>Kode Acak:</span>
            <input type="number" value={seed} onChange={(ev) => setSeed(ev.target.value)} style={{ width: 76, minHeight: 30, padding: '4px 8px' }} aria-label="Sampling seed" />
          </label>
          <button type="button" className="btn sm primary" onClick={drawSample} disabled={busy === 'sample'} title="Tarik Sampel (BR-QA-01): 10% acak + 100% risiko tinggi">
            {busy === 'sample' ? 'Menarik...' : 'Tarik Sampel Acak'}
          </button>
          <button type="button" className="btn sm" onClick={loadWorkspace}>Muat Ulang</button>
        </div>
      </div>

      {activeTab === 'evaluate' && (
        <div className="split mt">
          <Card title={`Antrean Kasus QA (${queue.length})`} sub="Pilih salah satu kasus di bawah untuk memeriksa percakapan dan memberikan penilaian.">
            <div style={{ overflowX: 'auto' }}>
              <table className="tbl">
                <thead>
                  <tr>
                    <th>Kasus</th>
                    <th>Risiko</th>
                    <th>Status QA</th>
                    <th>Skor</th>
                  </tr>
                </thead>
                <tbody>
                  {queue.map((item) => {
                    const inSample = sampledIds.includes(item.case_id)
                    return (
                      <tr
                        key={item.case_id}
                        className={`clickable ${selectedCaseId === item.case_id ? 'sel' : ''}`}
                        onClick={() => openEvidence(item.case_id)}
                      >
                        <td>
                          <div><strong>{item.customer_reference || item.case_id}</strong></div>
                          <div style={{ fontSize: 11, color: 'var(--muted)' }}>{item.category} · {item.status}</div>
                        </td>
                        <td>
                          <Sev v={item.severity} />
                          {item.mandatory_risk && <span className="badge b-red" style={{ marginLeft: 4 }}>Wajib Periksa</span>}
                          {inSample && <span className="badge b-blue" style={{ marginLeft: 4 }}>Terpilih</span>}
                        </td>
                        <td><StateBadge v={item.latest_review_status} /></td>
                        <td style={{ fontFamily: 'var(--font-mono)' }}>{item.latest_score != null ? `${item.latest_score}/80` : '—'}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
              {!queue.length && <Empty text='Belum ada kasus yang siap dievaluasi saat ini. Klik "Tarik Sampel Acak" atau tunggu kasus baru masuk.' />}
            </div>
          </Card>

          <div className="grid">
            <Card title="Bukti Percakapan & Penilaian" sub="Centang pesan dari percakapan nasabah untuk dijadikan bukti pendukung penilaian.">
              {!evidence ? (
                <Empty text="Pilih salah satu kasus di sebelah kiri untuk melihat isi percakapan dan mulai menilai." />
              ) : (
                <div className="form">
                  <dl className="kv">
                    <dt>Kasus</dt><dd><code>{evidence.case.case_id}</code> ({evidence.case.customer_reference})</dd>
                    <dt>Percakapan Sumber</dt><dd><code>{evidence.case.conversation_id || 'Tidak tertaut'}</code></dd>
                    <dt>Kategori / Severity</dt><dd>{evidence.case.category} · <Sev v={evidence.case.severity} /></dd>
                    <dt>Tool Calls</dt><dd>{(evidence.tool_calls || []).length} eksekusi</dd>
                  </dl>

                  <div className="qa-evidence-box">
                    <div className="row" style={{ justifyContent: 'space-between', marginBottom: 8 }}>
                      <strong style={{ fontSize: 12 }}>Transkrip Sumber ({(evidence.messages || []).length} pesan)</strong>
                      <span className="badge b-blue">{citedMessageIds.length} pesan ditandai sebagai bukti</span>
                    </div>
                    {!(evidence.messages || []).length ? (
                      <Empty text="Tidak ada pesan percakapan sumber." />
                    ) : (
                      <div className="qa-msg-list">
                        {evidence.messages.map((m) => {
                          const checked = citedMessageIds.includes(m.message_id)
                          return (
                            <label key={m.message_id} className={`qa-msg-item ${checked ? 'is-cited' : ''}`}>
                              <input type="checkbox" checked={checked} onChange={() => toggleMessageCitation(m.message_id)} />
                              <div style={{ flex: 1, minWidth: 0 }}>
                                <div style={{ fontSize: 11, color: 'var(--muted)' }}>
                                  <strong>{m.author_type}</strong> ({m.author_id}) · <code>{m.message_id}</code> · {formatTs(m.occurred_at)}
                                </div>
                                <div style={{ fontSize: 12, marginTop: 2, whiteSpace: 'pre-wrap' }}>{m.content}</div>
                              </div>
                            </label>
                          )
                        })}
                      </div>
                    )}
                  </div>

                  <div className="form2">
                    {QA_FIELDS.map((fld) => (
                      <label key={fld}>{fld} (0–10)
                        <input
                          type="number"
                          min={0}
                          max={10}
                          value={scores[fld]}
                          disabled={Boolean(autoFail)}
                          onChange={(ev) => setScores({ ...scores, [fld]: ev.target.value })}
                        />
                      </label>
                    ))}
                  </div>

                  <label>Auto-Fail Trigger (skor otomatis menjadi 0)
                    <select value={autoFail} onChange={(ev) => setAutoFail(ev.target.value)}>
                      <option value="">— Tidak ada pelanggaran fatal —</option>
                      {QA_AUTO_FAIL.map((o) => <option key={o} value={o}>{o}</option>)}
                    </select>
                  </label>

                  <label>Catatan Bukti &amp; Evaluasi
                    <textarea rows={2} value={reviewNotes} onChange={(ev) => setReviewNotes(ev.target.value)} placeholder="Ringkasan temuan berdasarkan pesan bukti yang ditandai..." />
                  </label>
                  <label>Referensi Tambahan Bukti (opsional)
                    <input value={evidenceNote} onChange={(ev) => setEvidenceNote(ev.target.value)} placeholder="Contoh: pesan #2 tidak menyertakan sitasi sumber" />
                  </label>

                  <div className="row">
                    <button type="button" className="btn primary" onClick={submitReview} disabled={busy === 'review'}>
                      {busy === 'review' ? 'Menyimpan...' : 'Simpan Evaluasi QA'}
                    </button>
                  </div>
                </div>
              )}
            </Card>
          </div>
        </div>
      )}

      {activeTab === 'reviews' && (
        <div className="split mt">
          <Card title={`Riwayat Evaluasi QA (${reviews.length})`} sub="Klik 'Catat Temuan' pada review untuk menautkan tindak lanjut berbasis bukti.">
            <div style={{ overflowX: 'auto' }}>
              <table className="tbl">
                <thead>
                  <tr>
                    <th>Review ID</th>
                    <th>Kasus &amp; Percakapan</th>
                    <th>Status</th>
                    <th>Skor</th>
                    <th>Bukti</th>
                    <th>Aksi</th>
                  </tr>
                </thead>
                <tbody>
                  {reviews.map((r) => (
                    <tr key={r.review_id}>
                      <td style={{ fontFamily: 'var(--font-mono)', fontSize: 11 }}>{r.review_id}</td>
                      <td>
                        <div><strong>{r.customer_reference || r.item_id}</strong></div>
                        <div style={{ fontSize: 11, color: 'var(--muted)' }}>{r.conversation_id || '—'} · oleh {r.reviewer_id}</div>
                      </td>
                      <td><StateBadge v={r.status} /></td>
                      <td style={{ fontFamily: 'var(--font-mono)' }}>{r.total}/{r.max_total}</td>
                      <td>{(r.evidence_refs?.message_ids || []).length} pesan</td>
                      <td>
                        <button
                          type="button"
                          className="btn sm"
                          onClick={() => setFo('review_id')({ target: { value: r.review_id } })}
                        >
                          Catat Temuan
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {!reviews.length && <Empty text="Belum ada review QA yang tersimpan." />}
            </div>
          </Card>

          <Card title="Catat Temuan QA (Findings)" sub="Temuan otomatis diarahkan ke agent-coach, knowledge-manager, atau root-cause-register.">
            <div className="form">
              <label>Review ID
                <input value={fo.review_id} onChange={setFo('review_id')} placeholder="QAR-..." />
              </label>
              <div className="form2">
                <label>Tipe Temuan
                  <select value={fo.type} onChange={setFo('type')}>
                    {QA_FINDING_TYPES.map((o) => <option key={o} value={o}>{o}</option>)}
                  </select>
                </label>
                <label>Severity
                  <select value={fo.severity} onChange={setFo('severity')}>
                    {SEVERITIES.map((o) => <option key={o} value={o}>{o}</option>)}
                  </select>
                </label>
              </div>
              <label>Deskripsi Temuan (wajib)
                <textarea value={fo.description} onChange={setFo('description')} rows={3} placeholder="Rincian ketidaksesuaian & rekomendasi perbaikan..." />
              </label>
              <div className="row">
                <button type="button" className="btn primary" onClick={submitFinding} disabled={busy === 'finding'}>
                  {busy === 'finding' ? 'Menyimpan...' : 'Daftarkan Temuan'}
                </button>
              </div>
            </div>
          </Card>
        </div>
      )}

      {activeTab === 'findings' && (
        <Card title={`Daftar Temuan & Tindak Lanjut (${findings.length})`} sub="Pantau status penyelesaian temuan QA per tenant." wide>
          <div className="row" style={{ marginBottom: 12 }}>
            {['ALL', 'OPEN', 'IN_PROGRESS', 'RESOLVED', 'CLOSED'].map((st) => (
              <button
                key={st}
                type="button"
                className={`approval-pill ${findingFilter === st ? 'active' : ''}`}
                onClick={() => setFindingFilter(st)}
              >
                {st}
              </button>
            ))}
          </div>
          <div style={{ overflowX: 'auto' }}>
            <table className="tbl">
              <thead>
                <tr>
                  <th>Finding ID</th>
                  <th>Tipe &amp; Tujuan</th>
                  <th>Severity</th>
                  <th>Deskripsi</th>
                  <th>Status</th>
                  <th>Aksi</th>
                </tr>
              </thead>
              <tbody>
                {findings.map((f) => (
                  <tr key={f.finding_id}>
                    <td style={{ fontFamily: 'var(--font-mono)', fontSize: 11 }}>{f.finding_id}</td>
                    <td>
                      <div><strong>{f.type}</strong></div>
                      <div style={{ fontSize: 11, color: 'var(--muted)' }}>→ {f.routed_to}</div>
                    </td>
                    <td><Sev v={f.severity} /></td>
                    <td style={{ maxWidth: 320 }}>{f.description}</td>
                    <td><StateBadge v={f.status} /></td>
                    <td>
                      <div className="row">
                        {f.status === 'OPEN' && (
                          <button type="button" className="btn sm" onClick={() => updateFindingStatus(f.finding_id, 'IN_PROGRESS')}>Proses</button>
                        )}
                        {f.status !== 'RESOLVED' && f.status !== 'CLOSED' && (
                          <button type="button" className="btn sm primary" onClick={() => updateFindingStatus(f.finding_id, 'RESOLVED')}>Selesaikan</button>
                        )}
                        {f.status === 'RESOLVED' && (
                          <button type="button" className="btn sm" onClick={() => updateFindingStatus(f.finding_id, 'CLOSED')}>Tutup</button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!findings.length && <Empty text="Belum ada temuan QA untuk filter ini." />}
          </div>
        </Card>
      )}
    </>
  )
}
