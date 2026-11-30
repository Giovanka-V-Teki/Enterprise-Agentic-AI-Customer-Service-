import React, { useCallback, useEffect, useMemo, useState } from 'react'
import { ApiError, req } from '../../api.js'
import { useForm } from '../../shared/useForm.js'
import { Card, Empty, Err, Json, StateBadge } from '../../shared/ui.jsx'

function canonicalJson(val) {
  if (val === null || typeof val !== 'object') return JSON.stringify(val)
  if (Array.isArray(val)) return '[' + val.map((item) => canonicalJson(item)).join(',') + ']'
  const keys = Object.keys(val).sort()
  return '{' + keys.map((k) => JSON.stringify(k) + ':' + canonicalJson(val[k])).join(',') + '}'
}

async function computeSha256Hex(obj) {
  if (!globalThis.crypto?.subtle) return null
  const data = new TextEncoder().encode(canonicalJson(obj))
  const digest = await globalThis.crypto.subtle.digest('SHA-256', data)
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, '0'))
    .join('')
}

function formatTs(iso) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString('id-ID', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function formatExpiry(item) {
  if (!item?.expires_at) return '—'
  if (item.is_expired) return `${formatTs(item.expires_at)} (Kedaluwarsa)`
  const mins = Math.max(0, Math.floor((item.remaining_seconds || 0) / 60))
  return `${formatTs(item.expires_at)} (${mins} mnt lagi)`
}

const FILTER_OPTIONS = [
  ['all', 'Semua'],
  ['pending', 'Menunggu Keputusan'],
  ['AWAITING_EXECUTION', 'Disetujui · Siap Eksekusi'],
  ['EXECUTED', 'Sudah Dieksekusi'],
  ['FAILED', 'Eksekusi Gagal'],
  ['DENIED', 'Ditolak'],
  ['expired', 'Kedaluwarsa'],
]

export default function Approvals({ role, session }) {
  const [e, setE] = useState(null)
  const [notice, setNotice] = useState(null)
  const [list, setList] = useState([])
  const [allItems, setAllItems] = useState([])
  const [filterState, setFilterState] = useState('all')
  const [det, setDet] = useState(null)
  const [showRequestForm, setShowRequestForm] = useState(false)
  const [busy, setBusy] = useState('')
  const [execArgsText, setExecArgsText] = useState('{}')
  const [computedHash, setComputedHash] = useState(null)
  const [parseError, setParseError] = useState(null)
  const [f, setF, resetF] = useForm({
    conversation_id: '',
    tool_name: 'card_limit_update',
    args: '{"last4":"4821","daily_limit":25000000}',
    justification: '',
    risk_class: 'WRITE_HIGH',
  })
  const [dec, setDec] = useForm({ decision: 'GRANTED', comment: '' })

  const currentActorId = session?.principal?.actor_id || ''

  const load = useCallback(async () => {
    setE(null)
    try {
      const [filteredRes, allRes] = await Promise.all([
        req(`/v1/approvals${filterState !== 'all' ? `?state=${encodeURIComponent(filterState)}` : ''}`, { role }),
        filterState === 'all' ? Promise.resolve(null) : req('/v1/approvals', { role }),
      ])
      const filteredItems = filteredRes.items || []
      setList(filteredItems)
      setAllItems(allRes ? allRes.items || [] : filteredItems)
    } catch (err) {
      setE(err)
    }
  }, [role, filterState])

  useEffect(() => {
    load()
  }, [load])

  const open = async (aid) => {
    setE(null)
    setNotice(null)
    setBusy('detail')
    try {
      const r = await req(`/v1/approvals/${encodeURIComponent(aid)}`, { role })
      setDet(r)
      setExecArgsText(JSON.stringify(r.arguments_snapshot || {}, null, 2))
    } catch (err) {
      setE(err)
    } finally {
      setBusy('')
    }
  }

  useEffect(() => {
    let active = true
    if (!det) {
      setComputedHash(null)
      setParseError(null)
      return undefined
    }
    try {
      const parsed = JSON.parse(execArgsText || '{}')
      if (!parsed || Array.isArray(parsed) || typeof parsed !== 'object') {
        setParseError('Argumen eksekusi harus berupa objek JSON.')
        setComputedHash(null)
        return undefined
      }
      setParseError(null)
      computeSha256Hex(parsed).then((hex) => {
        if (active) setComputedHash(hex)
      })
    } catch {
      setParseError('Format JSON argumen eksekusi tidak valid.')
      setComputedHash(null)
    }
    return () => {
      active = false
    }
  }, [det, execArgsText])

  const counts = useMemo(() => {
    const src = allItems.length ? allItems : list
    return {
      pending: src.filter((x) => x.effective_state === 'PENDING').length,
      awaiting: src.filter((x) => x.effective_state === 'GRANTED_AWAITING_EXECUTION').length,
      executed: src.filter((x) => x.effective_state === 'EXECUTED').length,
      closedOrFailed: src.filter((x) => ['DENIED', 'EXPIRED', 'GRANTED_EXPIRED', 'EXECUTION_FAILED'].includes(x.effective_state)).length,
    }
  }, [allItems, list])

  const isSelfRequest = Boolean(det && currentActorId && det.requested_by === currentActorId)
  const hashMatches = Boolean(det && computedHash && computedHash.toLowerCase() === String(det.arguments_hash || '').toLowerCase())

  const create = async () => {
    setE(null)
    setNotice(null)
    if (!f.conversation_id.trim()) {
      setE(new ApiError(400, 'E_VALIDATION', 'ID percakapan wajib diisi.'))
      return
    }
    if (!f.justification.trim()) {
      setE(new ApiError(400, 'E_VALIDATION', 'Justifikasi permintaan wajib diisi.'))
      return
    }
    setBusy('create')
    try {
      const args = JSON.parse(f.args)
      const r = await req('/v1/approvals', {
        method: 'POST',
        role,
        body: {
          conversation_id: f.conversation_id.trim(),
          tool_name: f.tool_name,
          args,
          justification: f.justification.trim(),
          risk_class: f.risk_class,
        },
      })
      setDet(r)
      setExecArgsText(JSON.stringify(r.arguments_snapshot || {}, null, 2))
      setNotice(`Permintaan persetujuan ${r.approval_id} dibuat dan menunggu tinjauan supervisor lain.`)
      resetF()
      setShowRequestForm(false)
      await load()
    } catch (err) {
      setE(err instanceof SyntaxError ? new ApiError(400, 'E_VALIDATION', 'Args harus JSON valid.') : err)
    } finally {
      setBusy('')
    }
  }

  const decide = async () => {
    if (!det) return
    setE(null)
    setNotice(null)
    if (isSelfRequest) {
      setE(new ApiError(403, 'E_UNAUTHORISED', 'Self-approval dilarang (RBAC-02): peminta tidak boleh menyetujui permintaannya sendiri.'))
      return
    }
    if (!dec.comment.trim()) {
      setE(new ApiError(400, 'E_VALIDATION', 'Komentar keputusan wajib diisi sebelum mengirim keputusan.'))
      return
    }
    setBusy('decide')
    try {
      const r = await req(`/v1/approvals/${encodeURIComponent(det.approval_id)}/decide`, {
        method: 'POST',
        role,
        body: { decision: dec.decision, comment: dec.comment.trim() },
      })
      setDet(r)
      setExecArgsText(JSON.stringify(r.arguments_snapshot || {}, null, 2))
      setNotice(
        r.decision === 'GRANTED'
          ? `Keputusan GRANTED tersimpan. Status eksekusi masih ${r.execution_status} sampai eksekusi terverifikasi dijalankan.`
          : `Permintaan ${r.approval_id} ditolak (DENIED).`
      )
      await load()
    } catch (err) {
      setE(err)
    } finally {
      setBusy('')
    }
  }

  const execute = async () => {
    if (!det) return
    setE(null)
    setNotice(null)
    let parsedArgs
    try {
      parsedArgs = JSON.parse(execArgsText)
    } catch {
      setE(new ApiError(400, 'E_VALIDATION', 'Format JSON argumen eksekusi tidak valid.'))
      return
    }
    setBusy('execute')
    try {
      const r = await req(`/v1/approvals/${encodeURIComponent(det.approval_id)}/execute`, {
        method: 'POST',
        role,
        body: {
          arguments: parsedArgs,
          expected_arguments_hash: det.arguments_hash,
        },
      })
      setDet(r)
      setNotice(`Eksekusi terverifikasi berhasil untuk ${r.approval_id} (${r.tool_name}).`)
      await load()
    } catch (err) {
      setE(err)
      try {
        const refreshed = await req(`/v1/approvals/${encodeURIComponent(det.approval_id)}`, { role })
        setDet(refreshed)
      } catch {
        // Keep original error visible if refresh also fails.
      }
      await load()
    } finally {
      setBusy('')
    }
  }

  return (
    <>
      <div className="grid g4">
        <Card><div className="stat"><span className="v">{counts.pending}</span><span className="l">Menunggu Keputusan</span><span className="d">Status PENDING aktif</span></div></Card>
        <Card><div className="stat"><span className="v">{counts.awaiting}</span><span className="l">Siap Dieksekusi</span><span className="d">GRANTED · belum jalan</span></div></Card>
        <Card><div className="stat"><span className="v">{counts.executed}</span><span className="l">Sudah Dieksekusi</span><span className="d">Terverifikasi SHA-256</span></div></Card>
        <Card><div className="stat"><span className="v">{counts.closedOrFailed}</span><span className="l">Ditolak / Kedaluwarsa / Gagal</span><span className="d">Perlu tindak lanjut / arsip</span></div></Card>
      </div>

      <div className="mt">
        <Err e={e} onClose={() => setE(null)} />
        {notice && <p className="alert ok">{notice}</p>}
      </div>

      <div className="approval-filter-bar mt">
        <div className="row">
          {FILTER_OPTIONS.map(([key, label]) => (
            <button
              key={key}
              type="button"
              className={`approval-pill ${filterState === key ? 'active' : ''}`}
              onClick={() => setFilterState(key)}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="row">
          <button type="button" className="btn sm" onClick={load} disabled={!!busy}>Muat ulang</button>
          <button
            type="button"
            className={`btn sm ${showRequestForm ? '' : 'primary'}`}
            onClick={() => setShowRequestForm((v) => !v)}
          >
            {showRequestForm ? 'Tutup Form Ajukan' : '+ Ajukan Permintaan'}
          </button>
        </div>
      </div>

      {showRequestForm && (
        <div className="mt">
          <Card title="Ajukan Persetujuan Tool Sensitif" sub="Gerbang dual-custody FR-ORC-005. Argumen dikunci dengan hash SHA-256 saat diajukan.">
            <div className="form">
              <div className="form2">
                <label>ID Percakapan
                  <input value={f.conversation_id} onChange={setF('conversation_id')} placeholder="CNV-..." />
                </label>
                <label>Kelas Risiko
                  <select value={f.risk_class} onChange={setF('risk_class')}>
                    <option value="WRITE_HIGH">WRITE_HIGH</option>
                    <option value="WRITE_MEDIUM">WRITE_MEDIUM</option>
                    <option value="WRITE_LOW">WRITE_LOW</option>
                  </select>
                </label>
              </div>
              <label>Tool Terdaftar (Non-Prohibited)
                <select value={f.tool_name} onChange={setF('tool_name')}>
                  <option value="card_limit_update">card_limit_update</option>
                  <option value="card_status_update">card_status_update</option>
                  <option value="create_case">create_case</option>
                  <option value="update_crm_ticket">update_crm_ticket</option>
                </select>
              </label>
              <label>Argumen Snapshot (JSON)
                <textarea value={f.args} onChange={setF('args')} rows={3} />
              </label>
              <label>Justifikasi Operasional (wajib)
                <input value={f.justification} onChange={setF('justification')} placeholder="Alasan bisnis atau verifikasi nasabah..." />
              </label>
              <div className="row">
                <button type="button" className="btn primary" onClick={create} disabled={busy === 'create'}>
                  {busy === 'create' ? 'Mengajukan...' : 'Ajukan Persetujuan'}
                </button>
              </div>
            </div>
          </Card>
        </div>
      )}

      <div className="split mt">
        <Card title={`Antrean Persetujuan (${list.length})`} sub="RBAC-02: peminta tidak dapat menyetujui permintaannya sendiri. Klik baris untuk meninjau & eksekusi.">
          <div style={{ overflowX: 'auto' }}>
            <table className="tbl">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Tool & Risiko</th>
                  <th>Peminta</th>
                  <th>Kedaluwarsa</th>
                  <th>Keputusan</th>
                  <th>Eksekusi</th>
                </tr>
              </thead>
              <tbody>
                {list.map((a) => (
                  <tr
                    key={a.approval_id}
                    className={`clickable ${det?.approval_id === a.approval_id ? 'sel' : ''}`}
                    onClick={() => open(a.approval_id)}
                  >
                    <td style={{ fontSize: 11, fontFamily: 'var(--font-mono)' }}>{a.approval_id}</td>
                    <td>
                      <div><strong>{a.tool_name}</strong></div>
                      <span className={`badge ${a.risk_class === 'WRITE_HIGH' ? 'b-red' : 'b-amber'}`}>{a.risk_class}</span>
                    </td>
                    <td>{a.requested_by}</td>
                    <td style={{ fontSize: 11 }}>{formatExpiry(a)}</td>
                    <td><StateBadge v={a.decision || (a.is_expired ? 'EXPIRED' : 'PENDING')} /></td>
                    <td><StateBadge v={a.execution_status || 'NOT_EXECUTED'} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!list.length && <Empty text="Tidak ada permintaan persetujuan untuk filter ini." />}
          </div>
        </Card>

        <div className="grid">
          <Card title="Tinjauan, Hash Argumen & Eksekusi Terverifikasi" sub="BR-ORC-07: status GRANTED belum mengeksekusi aksi sampai verifikasi hash SHA-256 dan eksekusi berhasil.">
            {!det ? (
              <Empty text="Pilih permintaan persetujuan di tabel sebelah kiri." />
            ) : (
              <div className="form">
                <div className="approval-banner">
                  <div className="row">
                    <strong>Status Siklus Hidup:</strong>
                    <StateBadge v={det.effective_state} />
                    <span className={`badge ${det.risk_class === 'WRITE_HIGH' ? 'b-red' : 'b-amber'}`}>{det.risk_class}</span>
                  </div>
                  {det.decision === 'GRANTED' && det.execution_status === 'NOT_EXECUTED' && !det.is_expired && (
                    <p className="alert info" style={{ margin: '8px 0 0' }}>
                      Status <strong>GRANTED</strong> berarti disetujui, namun <strong>aksi belum dieksekusi</strong>. Jalankan eksekusi terverifikasi di bawah agar transaksi tercatat <code>EXECUTED</code>.
                    </p>
                  )}
                </div>

                <dl className="kv">
                  <dt>ID Persetujuan</dt><dd><code>{det.approval_id}</code></dd>
                  <dt>Percakapan</dt><dd><code>{det.conversation_id}</code></dd>
                  <dt>Tool</dt><dd><strong>{det.tool_name}</strong></dd>
                  <dt>Peminta</dt><dd>{det.requested_by} · {formatTs(det.requested_at)}</dd>
                  <dt>Kedaluwarsa</dt><dd>{formatExpiry(det)}</dd>
                  <dt>Justifikasi</dt><dd>{det.justification || '—'}</dd>
                  <dt>Penyetuju</dt><dd>{det.approver_id ? `${det.approver_id} · ${formatTs(det.decided_at)}` : 'Belum diputuskan'}</dd>
                  {det.decision_comment && (<><dt>Komentar</dt><dd>{det.decision_comment}</dd></>)}
                </dl>

                <label>Hash Argumen Immutable (SHA-256)
                  <code className="hash">{det.arguments_hash}</code>
                </label>

                <div>
                  <label style={{ display: 'block', marginBottom: 6, color: 'var(--ink-soft)', fontSize: 11, fontWeight: 600 }}>Snapshot Argumen Terkunci</label>
                  <Json data={det.arguments_snapshot} />
                </div>

                {det.can_decide && (
                  <div className="approval-section">
                    <h4>1. Keputusan Dual-Custody</h4>
                    {isSelfRequest && (
                      <p className="alert err">
                        Peminta (<code>{det.requested_by}</code>) tidak dapat menyetujui permintaannya sendiri (RBAC-02). Minta supervisor lain untuk memutuskan.
                      </p>
                    )}
                    <div className="form2">
                      <label>Keputusan
                        <select value={dec.decision} onChange={setDec('decision')} disabled={isSelfRequest}>
                          <option value="GRANTED">GRANTED (Setujui)</option>
                          <option value="DENIED">DENIED (Tolak)</option>
                        </select>
                      </label>
                    </div>
                    <label>Komentar Keputusan (wajib)
                      <input value={dec.comment} onChange={setDec('comment')} placeholder="Alasan verifikasi & persetujuan..." disabled={isSelfRequest} />
                    </label>
                    <div className="row">
                      <button
                        type="button"
                        className="btn primary"
                        onClick={decide}
                        disabled={isSelfRequest || busy === 'decide'}
                      >
                        {busy === 'decide' ? 'Menyimpan...' : 'Kirim Keputusan'}
                      </button>
                    </div>
                  </div>
                )}

                {det.decision === 'GRANTED' && (
                  <div className="approval-section">
                    <h4>2. Batas Eksekusi Terverifikasi</h4>
                    {det.execution_status === 'EXECUTED' ? (
                      <>
                        <p className="alert ok">
                          Aksi berhasil dieksekusi oleh <strong>{det.executed_by}</strong> pada {formatTs(det.executed_at)} (Corr: <code>{det.execution_correlation_id || '—'}</code>).
                        </p>
                        <label style={{ display: 'block', marginBottom: 6, color: 'var(--ink-soft)', fontSize: 11, fontWeight: 600 }}>Hasil Eksekusi Aktual</label>
                        <Json data={det.execution_result} />
                      </>
                    ) : (
                      <>
                        {det.execution_status === 'FAILED' && (
                          <p className="alert err">
                            Eksekusi sebelumnya <strong>GAGAL</strong>: {det.execution_error || 'Upstream error'} (Status tetap <code>FAILED</code>, tidak diklaim berhasil).
                          </p>
                        )}
                        {det.is_expired ? (
                          <p className="alert err">
                            Persetujuan sudah kedaluwarsa. Eksekusi diblokir dan memerlukan permintaan persetujuan baru.
                          </p>
                        ) : (
                          <>
                            <label>Payload Argumen untuk Eksekusi (harus cocok 100% dengan hash SHA-256)
                              <textarea value={execArgsText} onChange={(ev) => setExecArgsText(ev.target.value)} rows={4} />
                            </label>
                            <div className="approval-hash-status">
                              {parseError ? (
                                <span className="badge b-red">{parseError}</span>
                              ) : computedHash ? (
                                <span className={`badge ${hashMatches ? 'b-green' : 'b-red'}`}>
                                  {hashMatches ? 'SHA-256 Cocok ✓ Siap Dieksekusi' : 'Hash Tidak Cocok — Argumen Berubah (BR-ORC-07) ✗'}
                                </span>
                              ) : null}
                            </div>
                            <div className="row">
                              <button
                                type="button"
                                className="btn primary"
                                onClick={execute}
                                disabled={busy === 'execute' || Boolean(parseError)}
                              >
                                {busy === 'execute' ? 'Mengeksekusi...' : 'Eksekusi Aksi Terverifikasi'}
                              </button>
                            </div>
                          </>
                        )}
                      </>
                    )}
                  </div>
                )}

                <div className="approval-section">
                  <h4>Riwayat Audit Persetujuan ({(det.audit_events || []).length})</h4>
                  {!(det.audit_events || []).length ? (
                    <Empty text="Belum ada jejak audit untuk permintaan ini pada sesi server saat ini." />
                  ) : (
                    <ul className="timeline">
                      {det.audit_events.map((ev) => (
                        <li key={ev.audit_id}>
                          <div><strong>{ev.action}</strong> · <span className={`badge ${ev.result === 'OK' ? 'b-green' : 'b-red'}`}>{ev.result}</span></div>
                          <div className="t">{formatTs(ev.occurred_at)} · {ev.actor_id} ({ev.actor_type}) · {ev.correlation_id}{ev.error_code ? ` · ${ev.error_code}` : ''}</div>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            )}
          </Card>
        </div>
      </div>
    </>
  )
}
