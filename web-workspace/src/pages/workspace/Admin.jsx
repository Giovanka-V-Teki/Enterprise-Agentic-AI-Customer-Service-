import React, { useCallback, useEffect, useState } from 'react'
import { req } from '../../api.js'
import { Card, Empty, Err } from '../../shared/ui.jsx'

export default function Admin({ role }) {
  const [e, setE] = useState(null)
  const [notice, setNotice] = useState('')
  const [activeTab, setActiveTab] = useState('tools') // 'tools' | 'roles' | 'config'
  const [overview, setOverview] = useState(null)
  const [toolsData, setToolsData] = useState(null)
  const [rolesData, setRolesData] = useState(null)
  const [configForm, setConfigForm] = useState(null)
  const [busy, setBusy] = useState('')

  const loadAll = useCallback(async () => {
    setE(null)
    setBusy('load')
    try {
      const [ov, tl, rl, cfg] = await Promise.all([
        req('/v1/admin/overview', { role }),
        req('/v1/admin/tools', { role }),
        req('/v1/admin/roles', { role }),
        req('/v1/admin/config', { role }),
      ])
      setOverview(ov)
      setToolsData(tl)
      setRolesData(rl)
      setConfigForm(cfg.runtime)
    } catch (err) {
      setE(err)
    } finally {
      setBusy('')
    }
  }, [role])

  useEffect(() => {
    loadAll()
  }, [loadAll])

  const toggleCircuit = async (tool) => {
    setE(null)
    setNotice('')
    setBusy(`tool-${tool.name}`)
    try {
      const nextOpen = !tool.circuit_open
      await req(`/v1/admin/tools/${encodeURIComponent(tool.name)}`, {
        method: 'PATCH',
        role,
        body: {
          circuit_open: nextOpen,
          reason: nextOpen ? 'admin_manual_circuit_open' : 'admin_manual_circuit_close',
        },
      })
      setNotice(
        nextOpen
          ? `Circuit breaker untuk tool "${tool.name}" dibuka (dinonaktifkan sementara).`
          : `Circuit breaker untuk tool "${tool.name}" ditutup (aktif kembali).`,
      )
      await loadAll()
    } catch (err) {
      setE(err)
    } finally {
      setBusy('')
    }
  }

  const saveConfig = async (ev) => {
    ev.preventDefault()
    if (!configForm) return
    setE(null)
    setNotice('')
    setBusy('config')
    try {
      await req('/v1/admin/config', {
        method: 'PATCH',
        role,
        body: {
          default_sla_warning_pct: Number(configForm.default_sla_warning_pct),
          max_tool_timeout_ms: Number(configForm.max_tool_timeout_ms),
          email_outbound_enabled: Boolean(configForm.email_outbound_enabled),
          maintenance_banner: configForm.maintenance_banner || '',
          reason: 'admin_console_config_update',
        },
      })
      setNotice('Konfigurasi operasional berhasil disimpan dan dicatat ke audit log.')
      await loadAll()
    } catch (err) {
      setE(err)
    } finally {
      setBusy('')
    }
  }

  const integrations = overview?.integrations
  const tools = toolsData?.tools || []
  const prohibited = toolsData?.prohibited || []
  const roles = rolesData?.roles || []
  const invariants = rolesData?.rbac_invariants || []

  return (
    <>
      <Err e={e} onClose={() => setE(null)} />
      {notice && <p className="alert ok">{notice}</p>}

      {overview && (
        <div className="grid g4">
          <Card>
            <div className="stat">
              <span className="v">{overview.tools_summary.registered}</span>
              <span className="l">Tool Terdaftar</span>
              <span className="d">
                Circuit terbuka: {overview.tools_summary.open_circuits} · Terlarang: {overview.tools_summary.prohibited}
              </span>
            </div>
          </Card>
          <Card>
            <div className="stat">
              <span className="v">{overview.roles_summary.total}</span>
              <span className="l">Peran RBAC</span>
              <span className="d">{overview.roles_summary.human_roles} peran manusia · 1 peran AI</span>
            </div>
          </Card>
          <Card>
            <div className="stat">
              <span className="v" style={{ color: overview.audit_chain.valid ? '#027a48' : '#b42318' }}>
                {overview.audit_chain.valid ? 'VALID' : 'RUSAK'}
              </span>
              <span className="l">Integritas Hash-Chain Audit</span>
              <span className="d">Tenant: {overview.tenant_id}</span>
            </div>
          </Card>
          <Card>
            <div className="stat">
              <span className="v">{integrations?.llm_provider || '—'}</span>
              <span className="l">Provider AI Aktif</span>
              <span className="d">
                Model: {integrations?.llm_model || '—'} · DB: {integrations?.database_dialect || '—'}
              </span>
            </div>
          </Card>
        </div>
      )}

      <div className="approval-filter-bar mt" style={{ marginBottom: 16 }}>
        <div className="row" style={{ gap: 6 }}>
          <button
            type="button"
            className={`approval-pill ${activeTab === 'tools' ? 'active' : ''}`}
            onClick={() => setActiveTab('tools')}
          >
            Tool Registry &amp; Guardrails ({tools.length})
          </button>
          <button
            type="button"
            className={`approval-pill ${activeTab === 'roles' ? 'active' : ''}`}
            onClick={() => setActiveTab('roles')}
          >
            Role &amp; Matriks Izin ({roles.length})
          </button>
          <button
            type="button"
            className={`approval-pill ${activeTab === 'config' ? 'active' : ''}`}
            onClick={() => setActiveTab('config')}
          >
            Konfigurasi &amp; Integrasi Aman
          </button>
        </div>
        <button type="button" className="btn sm" onClick={loadAll} disabled={busy === 'load'}>
          {busy === 'load' ? 'Memuat...' : 'Muat Ulang'}
        </button>
      </div>

      {activeTab === 'tools' && (
        <div className="grid">
          <Card
            title="Registri Tool AI (Tool Gateway)"
            sub="Kelola status circuit breaker untuk setiap tool yang dapat dipanggil AI. Perubahan dicatat otomatis di audit log."
          >
            {tools.length === 0 ? (
              <Empty text="Belum ada tool terdaftar." />
            ) : (
              <div style={{ overflowX: 'auto' }}>
                <table className="tbl">
                  <thead>
                    <tr>
                      <th>Nama Tool</th>
                      <th>Risiko</th>
                      <th>Min. Verifikasi</th>
                      <th>Approval</th>
                      <th>Timeout</th>
                      <th>Status Circuit</th>
                      <th>Aksi</th>
                    </tr>
                  </thead>
                  <tbody>
                    {tools.map((t) => (
                      <tr key={t.name}>
                        <td>
                          <strong>{t.name}</strong>
                          <div style={{ fontSize: 11, color: 'var(--muted)' }}>v{t.version}</div>
                        </td>
                        <td>
                          <span className={`badge ${t.risk === 'WRITE_HIGH' ? 'b-red' : t.risk === 'READ' ? 'b-blue' : ''}`}>
                            {t.risk}
                          </span>
                        </td>
                        <td>{t.al}</td>
                        <td>{t.approval ? 'Wajib Supervisor' : 'Tidak'}</td>
                        <td>{t.timeout_ms} ms</td>
                        <td>
                          {t.circuit_open ? (
                            <span className="badge b-red">DINONAKTIFKAN (OPEN)</span>
                          ) : (
                            <span className="badge" style={{ background: '#ecfdf3', color: '#027a48' }}>AKTIF</span>
                          )}
                        </td>
                        <td>
                          <button
                            type="button"
                            className={`btn sm ${t.circuit_open ? 'primary' : ''}`}
                            disabled={busy === `tool-${t.name}`}
                            onClick={() => toggleCircuit(t)}
                          >
                            {busy === `tool-${t.name}`
                              ? 'Menyimpan...'
                              : t.circuit_open
                                ? 'Aktifkan Kembali'
                                : 'Nonaktifkan Sementara'}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>

          <Card
            title={`Daftar Aksi Terlarang Permanen (${prohibited.length})`}
            sub="Aksi berisiko kritis yang diblokir secara permanen oleh policy engine dan tidak dapat diaktifkan."
            className="mt"
          >
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              {prohibited.map((name) => (
                <span key={name} className="badge b-red">{name}</span>
              ))}
            </div>
          </Card>
        </div>
      )}

      {activeTab === 'roles' && (
        <Card
          title="Matriks Role & Izin (RBAC)"
          sub="Batas kewenangan sistem bersifat deny-by-default. Role admin tidak memiliki akses isi percakapan nasabah (RBAC-05)."
        >
          {invariants.length > 0 && (
            <div className="alert info" style={{ marginBottom: 14, fontSize: 12 }}>
              <strong>Aturan Keamanan Utama:</strong>
              <ul style={{ margin: '6px 0 0 18px', padding: 0 }}>
                {invariants.map((inv, idx) => (
                  <li key={idx}>{inv}</li>
                ))}
              </ul>
            </div>
          )}
          <div style={{ overflowX: 'auto' }}>
            <table className="tbl">
              <thead>
                <tr>
                  <th>Role</th>
                  <th>Tipe</th>
                  <th>Akses Percakapan</th>
                  <th>Daftar Izin</th>
                </tr>
              </thead>
              <tbody>
                {roles.map((r) => (
                  <tr key={r.role}>
                    <td><strong>{r.role}</strong></td>
                    <td>{r.is_human ? 'Manusia' : 'Sistem (AI)'}</td>
                    <td>
                      {r.can_read_conversations ? (
                        <span className="badge b-blue">Diizinkan</span>
                      ) : (
                        <span className="badge">Dibatasi (Tanpa PII Chat)</span>
                      )}
                    </td>
                    <td>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                        {r.permissions.map((p) => (
                          <code key={p} style={{ fontSize: 11 }}>{p}</code>
                        ))}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {activeTab === 'config' && (
        <div className="split">
          <Card
            title="Pengaturan Operasional Runtime"
            sub="Perubahan divalidasi oleh server dan langsung dicatat ke audit log."
          >
            {!configForm ? (
              <Empty text="Memuat konfigurasi..." />
            ) : (
              <form className="form" onSubmit={saveConfig}>
                <label>
                  Ambang Peringatan SLA At-Risk (50–95%)
                  <input
                    type="number"
                    min={50}
                    max={95}
                    value={configForm.default_sla_warning_pct}
                    onChange={(ev) =>
                      setConfigForm((prev) => ({ ...prev, default_sla_warning_pct: ev.target.value }))
                    }
                  />
                </label>
                <label>
                  Batas Maksimal Timeout Tool (1000–30000 ms)
                  <input
                    type="number"
                    min={1000}
                    max={30000}
                    value={configForm.max_tool_timeout_ms}
                    onChange={(ev) =>
                      setConfigForm((prev) => ({ ...prev, max_tool_timeout_ms: ev.target.value }))
                    }
                  />
                </label>
                <label style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <input
                    type="checkbox"
                    checked={Boolean(configForm.email_outbound_enabled)}
                    onChange={(ev) =>
                      setConfigForm((prev) => ({ ...prev, email_outbound_enabled: ev.target.checked }))
                    }
                    style={{ width: 'auto' }}
                  />
                  <span>Aktifkan Pengiriman Email Keluar (SMTP)</span>
                </label>
                <label>
                  Banner Pemberitahuan Pemeliharaan (opsional, maks. 200 karakter)
                  <input
                    type="text"
                    maxLength={200}
                    value={configForm.maintenance_banner || ''}
                    onChange={(ev) =>
                      setConfigForm((prev) => ({ ...prev, maintenance_banner: ev.target.value }))
                    }
                    placeholder="Kosongkan jika tidak ada pemeliharaan terjadwal"
                  />
                </label>
                <div className="row">
                  <button type="submit" className="btn primary" disabled={busy === 'config'}>
                    {busy === 'config' ? 'Menyimpan...' : 'Simpan Konfigurasi'}
                  </button>
                </div>
              </form>
            )}
          </Card>

          <Card
            title="Status Integrasi & Lingkungan (Secret-Safe)"
            sub="Kredensial, API key, dan password tidak pernah ditampilkan di antarmuka maupun respons API."
          >
            {!integrations ? (
              <Empty text="Memuat status integrasi..." />
            ) : (
              <dl className="kv">
                <dt>Lingkungan</dt><dd><strong>{integrations.environment}</strong></dd>
                <dt>Database</dt><dd>{integrations.database_dialect}</dd>
                <dt>LLM Provider</dt><dd>{integrations.llm_provider} ({integrations.llm_model})</dd>
                <dt>Status API Key LLM</dt>
                <dd>{integrations.llm_api_key_configured ? 'Terkonfigurasi (Disembunyikan)' : 'Belum dikonfigurasi'}</dd>
                <dt>Konfigurasi JWT</dt>
                <dd>{integrations.jwt_configured ? 'Valid (Kunci Disembunyikan)' : 'Perlu diperiksa'}</dd>
                <dt>SMTP Email</dt>
                <dd>{integrations.email_smtp_host}:{integrations.email_smtp_port} ({integrations.email_from})</dd>
                <dt>Dev Auth (Customer / Staff)</dt>
                <dd>
                  {integrations.dev_customer_auth_enabled ? 'Aktif' : 'Nonaktif'} /{' '}
                  {integrations.dev_staff_auth_enabled ? 'Aktif' : 'Nonaktif'}
                </dd>
              </dl>
            )}
          </Card>
        </div>
      )}
    </>
  )
}
