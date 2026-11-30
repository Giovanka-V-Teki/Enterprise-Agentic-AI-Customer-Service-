import React, { useCallback, useEffect, useRef, useState } from 'react'
import { req, ApiError } from '../../api.js'
import { Card, Err, Empty } from '../../shared/ui.jsx'

export function KnowledgeManager({ role }) {
  const [documents, setDocuments] = useState([])
  const [selected, setSelected] = useState(null)
  const [editing, setEditing] = useState(null)
  const [editFile, setEditFile] = useState(null)
  const [savingEdit, setSavingEdit] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(null)
  const [deleting, setDeleting] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)
  const [copied, setCopied] = useState(false)

  // Creation panel state
  const [showCreate, setShowCreate] = useState(false)
  const [createMode, setCreateMode] = useState('upload') // 'upload' | 'write'
  const [uploadFile, setUploadFile] = useState(null)
  const [uploadName, setUploadName] = useState('')
  const [uploadSize, setUploadSize] = useState(0)
  const [uploading, setUploading] = useState(false)
  const [isDragOver, setIsDragOver] = useState(false)

  // Direct text creation state
  const [directTitle, setDirectTitle] = useState('')
  const [directContent, setDirectContent] = useState('')
  const [directSubmitting, setDirectSubmitting] = useState(false)

  // Filter & search state
  const [searchQuery, setSearchQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState('all')

  // Unit 11 workspace tabs: 'documents' | 'articles' | 'retrieval'
  const [workspaceTab, setWorkspaceTab] = useState('documents')

  // Unit 11 Article Lifecycle state
  const [articles, setArticles] = useState([])
  const [articlesLoading, setArticlesLoading] = useState(false)
  const [articleStatusFilter, setArticleStatusFilter] = useState('all')
  const [selectedArticle, setSelectedArticle] = useState(null)
  const [showCreateArticle, setShowCreateArticle] = useState(false)
  const [newArticle, setNewArticle] = useState({
    title: '',
    body: '',
    language: 'id',
    access_level: 'CUSTOMER',
    expires_at: new Date(Date.now() + 180 * 86400 * 1000).toISOString().slice(0, 10),
  })
  const [newVersionBody, setNewVersionBody] = useState('')
  const [newVersionExpiry, setNewVersionExpiry] = useState(
    new Date(Date.now() + 180 * 86400 * 1000).toISOString().slice(0, 10)
  )
  const [articleBusy, setArticleBusy] = useState('')

  // Unit 11 Retrieval Test Console state
  const [testQuery, setTestQuery] = useState('')
  const [testLang, setTestLang] = useState('id')
  const [testAudience, setTestAudience] = useState('customer')
  const [testRunning, setTestRunning] = useState(false)
  const [testResult, setTestResult] = useState(null)

  const canAuthorArticles = role === 'knowledge_manager'
  const fileInputRef = useRef(null)

  const loadArticles = useCallback(async () => {
    setArticlesLoading(true)
    try {
      const qs = articleStatusFilter !== 'all' ? `?status=${encodeURIComponent(articleStatusFilter)}` : ''
      const r = await req(`/v1/knowledge/articles${qs}`, { role })
      setArticles(r.items || [])
    } catch (err) {
      setError(err)
    } finally {
      setArticlesLoading(false)
    }
  }, [role, articleStatusFilter])

  useEffect(() => {
    if (workspaceTab === 'articles') loadArticles()
  }, [workspaceTab, loadArticles])

  const openArticleDetail = async (articleId) => {
    setError(null)
    setNotice(null)
    setArticleBusy('detail')
    try {
      const art = await req(`/v1/knowledge/articles/${encodeURIComponent(articleId)}`, { role })
      setSelectedArticle(art)
      const latest = art.versions?.[0]
      setNewVersionBody(latest?.body || '')
    } catch (err) {
      setError(err)
    } finally {
      setArticleBusy('')
    }
  }

  const createDraftArticle = async (event) => {
    event.preventDefault()
    setError(null)
    setNotice(null)
    if (!newArticle.title.trim() || !newArticle.body.trim()) {
      setError(new ApiError(400, 'VALIDATION', 'Judul dan isi artikel wajib diisi.'))
      return
    }
    setArticleBusy('create')
    try {
      const expIso = `${newArticle.expires_at}T23:59:59Z`
      const r = await req('/v1/knowledge/articles', {
        method: 'POST',
        role,
        body: {
          title: newArticle.title.trim(),
          body: newArticle.body.trim(),
          language: newArticle.language,
          access_level: newArticle.access_level,
          expires_at: expIso,
          status: 'DRAFT',
        },
      })
      setNotice(`Artikel draft ${r.article_id} (v1) dibuat. Ajukan review lalu publikasikan agar aktif di retrieval AI.`)
      setNewArticle({
        title: '',
        body: '',
        language: 'id',
        access_level: 'CUSTOMER',
        expires_at: new Date(Date.now() + 180 * 86400 * 1000).toISOString().slice(0, 10),
      })
      setShowCreateArticle(false)
      await loadArticles()
      await openArticleDetail(r.article_id)
    } catch (err) {
      setError(err)
    } finally {
      setArticleBusy('')
    }
  }

  const addDraftVersion = async (event) => {
    event.preventDefault()
    if (!selectedArticle) return
    setError(null)
    setNotice(null)
    if (!newVersionBody.trim()) {
      setError(new ApiError(400, 'VALIDATION', 'Isi versi baru wajib diisi.'))
      return
    }
    setArticleBusy('version')
    try {
      const r = await req(`/v1/knowledge/articles/${encodeURIComponent(selectedArticle.article_id)}/versions`, {
        method: 'POST',
        role,
        body: {
          body: newVersionBody.trim(),
          expires_at: `${newVersionExpiry}T23:59:59Z`,
        },
      })
      setNotice(`Versi baru v${r.version_no} (DRAFT) dibuat. Versi aktif sebelumnya tetap berlaku sampai v${r.version_no} dipublikasikan.`)
      await loadArticles()
      await openArticleDetail(selectedArticle.article_id)
    } catch (err) {
      setError(err)
    } finally {
      setArticleBusy('')
    }
  }

  const transitionVersion = async (articleId, versionId, targetStatus) => {
    setError(null)
    setNotice(null)
    setArticleBusy(`tr-${versionId}-${targetStatus}`)
    try {
      const updated = await req(
        `/v1/knowledge/articles/${encodeURIComponent(articleId)}/versions/${encodeURIComponent(versionId)}/transition`,
        { method: 'POST', role, body: { target_status: targetStatus } }
      )
      setSelectedArticle(updated)
      setNotice(`Status versi berhasil diubah ke ${targetStatus}.`)
      await loadArticles()
    } catch (err) {
      setError(err)
    } finally {
      setArticleBusy('')
    }
  }

  const archiveDoc = async (documentId) => {
    setError(null)
    setNotice(null)
    try {
      const r = await req(`/v1/knowledge/documents/${encodeURIComponent(documentId)}/archive`, { method: 'POST', role })
      setNotice(r.message || 'Dokumen berhasil diarsipkan.')
      await load()
      if (selected && selected.document_id === documentId) {
        setSelected(await req(`/v1/knowledge/documents/${encodeURIComponent(documentId)}`, { role }))
      }
    } catch (err) {
      setError(err)
    }
  }

  const restoreDoc = async (documentId) => {
    setError(null)
    setNotice(null)
    try {
      const r = await req(`/v1/knowledge/documents/${encodeURIComponent(documentId)}/restore`, { method: 'POST', role })
      setNotice(r.message || 'Dokumen berhasil dipulihkan.')
      await load()
      if (selected && selected.document_id === documentId) {
        setSelected(await req(`/v1/knowledge/documents/${encodeURIComponent(documentId)}`, { role }))
      }
    } catch (err) {
      setError(err)
    }
  }

  const runRetrievalTest = async (event) => {
    event.preventDefault()
    setError(null)
    const q = testQuery.trim()
    if (!q) {
      setError(new ApiError(400, 'EMPTY_QUERY', 'Masukkan pertanyaan uji retrieval terlebih dahulu.'))
      return
    }
    setTestRunning(true)
    try {
      const url = `/v1/knowledge/search?q=${encodeURIComponent(q)}&lang=${encodeURIComponent(testLang)}&audience=${encodeURIComponent(testAudience)}`
      const res = await req(url, { role })
      setTestResult(res)
    } catch (err) {
      setError(err)
    } finally {
      setTestRunning(false)
    }
  }

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const r = await req('/v1/knowledge/documents', { role })
      setDocuments(r.items || [])
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }, [role])

  useEffect(() => {
    load()
    const refreshOnFocus = () => {
      if (document.visibilityState === 'visible') load()
    }
    window.addEventListener('focus', refreshOnFocus)
    document.addEventListener('visibilitychange', refreshOnFocus)
    return () => {
      window.removeEventListener('focus', refreshOnFocus)
      document.removeEventListener('visibilitychange', refreshOnFocus)
    }
  }, [load])

  const MAX_SIZE = 10 * 1024 * 1024
  const EXT_ALLOWED = ['.pdf', '.docx', '.txt']

  const handleFile = (file) => {
    if (!file) return
    const ext = '.' + file.name.split('.').pop().toLowerCase()
    if (!EXT_ALLOWED.includes(ext)) {
      setError(new ApiError(400, 'UNSUPPORTED_FORMAT', 'Format berkas tidak didukung. Harap gunakan: ' + EXT_ALLOWED.join(', ')))
      return
    }
    if (file.size > MAX_SIZE) {
      setError(new ApiError(400, 'FILE_TOO_LARGE', 'Ukuran berkas terlalu besar (maksimal 10 MB).'))
      return
    }
    setUploadFile(file)
    setUploadName(file.name)
    setUploadSize(file.size)
    setError(null)
    setNotice(null)
  }

  const handleFileChange = (event) => {
    const file = event.target.files && event.target.files[0]
    handleFile(file)
  }

  const handleDrop = (e) => {
    e.preventDefault()
    setIsDragOver(false)
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      handleFile(e.dataTransfer.files[0])
    }
  }

  const clearFile = () => {
    setUploadFile(null)
    setUploadName('')
    setUploadSize(0)
    if (fileInputRef.current) fileInputRef.current.value = ''
  }

  const upload = async (event) => {
    event.preventDefault()
    setError(null)
    setNotice(null)
    if (!uploadFile) {
      setError(new ApiError(400, 'NO_FILE', 'Pilih berkas terlebih dahulu.'))
      return
    }

    setUploading(true)
    const formData = new FormData()
    formData.append('file', uploadFile)
    try {
      const result = await req('/v1/knowledge/documents/upload', { method: 'POST', role, body: formData })
      setNotice(
        result.status === 'ready'
          ? `Dokumen "${uploadName}" berhasil diproses & diindeks! Status: Siap (${result.chunk_count || 0} potongan teks aktif untuk AI Agent).`
          : (result.message || `Dokumen berstatus ${statusLabel(result.status)}.`)
      )
      clearFile()
      setShowCreate(false)
      await load()
    } catch (err) {
      setError(err)
    } finally {
      setUploading(false)
    }
  }

  const handleDirectSubmit = async (event) => {
    event.preventDefault()
    setError(null)
    setNotice(null)
    const title = directTitle.trim()
    const content = directContent.trim()
    if (!title) {
      setError(new ApiError(400, 'EMPTY_TITLE', 'Judul dokumen wajib diisi.'))
      return
    }
    if (!content) {
      setError(new ApiError(400, 'EMPTY_CONTENT', 'Isi teks pengetahuan wajib diisi.'))
      return
    }

    setDirectSubmitting(true)
    try {
      const safeFilename = `${title.replace(/[^a-zA-Z0-9_\-\u00C0-\u017F ]/g, '').trim() || 'knowledge_article'}.txt`
      const file = new File([content], safeFilename, { type: 'text/plain;charset=utf-8' })
      const formData = new FormData()
      formData.append('file', file)
      formData.append('title', title)

      const result = await req('/v1/knowledge/documents/upload', { method: 'POST', role, body: formData })
      setNotice(
        result.status === 'ready'
          ? `Knowledge "${title}" berhasil disimpan & diindeks! (${result.chunk_count || 0} potongan teks siap digunakan AI).`
          : (result.message || 'Dokumen pengetahuan berhasil disimpan.')
      )
      setDirectTitle('')
      setDirectContent('')
      setShowCreate(false)
      await load()
    } catch (err) {
      setError(err)
    } finally {
      setDirectSubmitting(false)
    }
  }

  const retry = async (documentId) => {
    setError(null)
    try {
      const result = await req(`/v1/knowledge/documents/${encodeURIComponent(documentId)}/retry`, { method: 'POST', role })
      setNotice(result.message || 'Dokumen sedang diproses ulang.')
      await load()
    } catch (err) {
      setError(err)
    }
  }

  const openDetail = async (documentId) => {
    setError(null)
    setCopied(false)
    try {
      const doc = await req(`/v1/knowledge/documents/${encodeURIComponent(documentId)}`, { role })
      setSelected(doc)
      window.scrollTo({ top: 0, behavior: 'smooth' })
    } catch (err) {
      setError(err)
    }
  }

  const copyText = (text) => {
    if (!text) return
    navigator.clipboard?.writeText(text).then(() => {
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    })
  }

  const openEdit = async (documentId) => {
    setError(null)
    setNotice(null)
    try {
      const doc = await req(`/v1/knowledge/documents/${encodeURIComponent(documentId)}`, { role })
      setEditing({
        document_id: doc.document_id,
        title: doc.title || doc.original_filename || '',
        content: doc.content || '',
        original_filename: doc.original_filename,
        version_no: doc.version_no,
      })
      setEditFile(null)
      setConfirmDelete(null)
      window.scrollTo({ top: 0, behavior: 'smooth' })
    } catch (err) {
      setError(err)
    }
  }

  const handleEditFileChange = (event) => {
    const file = event.target.files && event.target.files[0]
    if (!file) {
      setEditFile(null)
      return
    }
    setEditFile(file)
    setError(null)
  }

  const saveEdit = async (event) => {
    event.preventDefault()
    if (!editing) return
    setError(null)
    setNotice(null)
    const trimmedTitle = (editing.title || '').trim()
    if (!trimmedTitle) {
      setError(new ApiError(400, 'EMPTY_TITLE', 'Judul dokumen tidak boleh kosong.'))
      return
    }

    setSavingEdit(true)
    try {
      let result
      if (editFile) {
        const ext = '.' + editFile.name.split('.').pop().toLowerCase()
        if (!EXT_ALLOWED.includes(ext)) {
          setError(new ApiError(400, 'UNSUPPORTED_FORMAT', 'Format berkas pengganti tidak didukung. Terima: ' + EXT_ALLOWED.join(', ')))
          setSavingEdit(false)
          return
        }
        if (editFile.size > MAX_SIZE) {
          setError(new ApiError(400, 'FILE_TOO_LARGE', 'Berkas pengganti terlalu besar (maks 10 MB).'))
          setSavingEdit(false)
          return
        }
        if (!editFile.size) {
          setError(new ApiError(400, 'EMPTY_FILE', 'Berkas pengganti kosong.'))
          setSavingEdit(false)
          return
        }
        const formData = new FormData()
        formData.append('file', editFile)
        formData.append('title', trimmedTitle)
        result = await req(`/v1/knowledge/documents/${encodeURIComponent(editing.document_id)}/replace`, {
          method: 'POST',
          role,
          body: formData,
        })
      } else {
        const trimmedContent = (editing.content || '').trim()
        if (!trimmedContent) {
          setError(new ApiError(400, 'EMPTY_CONTENT', 'Isi teks dokumen tidak boleh kosong.'))
          setSavingEdit(false)
          return
        }
        result = await req(`/v1/knowledge/documents/${encodeURIComponent(editing.document_id)}`, {
          method: 'PUT',
          role,
          body: { title: trimmedTitle, content: editing.content },
        })
      }
      setNotice(`${result.message || 'Dokumen berhasil diperbarui.'} Versi: v${result.version_no}; ${result.chunk_count || 0} potongan terindeks.`)
      const editedId = editing.document_id
      setEditing(null)
      setEditFile(null)
      await load()
      if (selected && selected.document_id === editedId) {
        setSelected(await req(`/v1/knowledge/documents/${encodeURIComponent(editedId)}`, { role }))
      }
    } catch (err) {
      setError(err)
    } finally {
      setSavingEdit(false)
    }
  }

  const askDelete = (doc) => {
    setError(null)
    setNotice(null)
    setConfirmDelete(doc)
  }

  const executeDelete = async () => {
    if (!confirmDelete) return
    setError(null)
    setNotice(null)
    setDeleting(true)
    try {
      const targetId = confirmDelete.document_id
      const result = await req(`/v1/knowledge/documents/${encodeURIComponent(targetId)}`, { method: 'DELETE', role })
      setNotice(result.message || 'Dokumen pengetahuan berhasil dihapus.')
      if (selected && selected.document_id === targetId) setSelected(null)
      if (editing && editing.document_id === targetId) {
        setEditing(null)
        setEditFile(null)
      }
      setConfirmDelete(null)
      await load()
    } catch (err) {
      setError(err)
    } finally {
      setDeleting(false)
    }
  }

  const statusLabel = (s) => {
    const map = { pending: 'Menunggu', processing: 'Sedang diproses', ready: 'Siap', failed: 'Gagal', archived: 'Diarsipkan' }
    return map[s] || s
  }

  const statusBadgeClass = (s) => {
    const map = { ready: 'b-green', processing: 'b-blue', pending: 'b-amber', failed: 'b-red', archived: 'b-gray' }
    return `badge ${map[s] || 'b-gray'}`
  }

  const articleBadgeClass = (s) => {
    const map = { PUBLISHED: 'b-green', IN_REVIEW: 'b-blue', DRAFT: 'b-amber', EXPIRED: 'b-red', ARCHIVED: 'b-gray' }
    return `badge ${map[s] || 'b-gray'}`
  }

  // Calculated overview stats
  const totalDocs = documents.length
  const readyDocs = documents.filter((d) => d.status === 'ready').length
  const totalChunks = documents.reduce((acc, d) => acc + (d.chunk_count || 0), 0)
  const totalSizeBytes = documents.reduce((acc, d) => acc + (d.file_size || 0), 0)
  const totalSizeFormatted = (totalSizeBytes / 1024).toFixed(1) + ' KB'

  // Filtered documents
  const filteredDocs = documents.filter((d) => {
    const matchesSearch =
      !searchQuery ||
      (d.title || '').toLowerCase().includes(searchQuery.toLowerCase()) ||
      (d.original_filename || '').toLowerCase().includes(searchQuery.toLowerCase()) ||
      (d.uploaded_by || '').toLowerCase().includes(searchQuery.toLowerCase())

    const matchesStatus = statusFilter === 'all' || d.status === statusFilter
    return matchesSearch && matchesStatus
  })

  return (
    <section className="km-workspace">
      {/* Global Alerts / Notices */}
      <Err e={error} onClose={() => setError(null)} />
      {notice && (
        <div className="alert ok chat-notice" role="status">
          <span>{notice}</span>
          <button type="button" className="btn sm" style={{ marginLeft: 'auto' }} onClick={() => setNotice(null)}>✕</button>
        </div>
      )}

      {/* =========================================================================
          VIEW MODE 1: DEDICATED EDIT SCREEN
          ========================================================================= */}
      {editing ? (
        <div>
          <div className="km-view-header">
            <button
              type="button"
              className="km-back-btn"
              onClick={() => { setEditing(null); setEditFile(null) }}
            >
              ← Kembali ke Katalog Dokumen
            </button>
            <span className="badge b-gray" style={{ fontSize: '11px', fontFamily: 'var(--font-mono)' }}>
              Versi Dokumen: v{editing.version_no}
            </span>
          </div>

          <Card
            title={`Edit Dokumen: ${editing.original_filename || editing.title}`}
            sub="Perbarui judul, sunting teks dokumen secara langsung, atau unggah berkas revisi pengganti untuk diindeks ulang ke sistem AI."
            wide
          >
            <form className="form" onSubmit={saveEdit}>
              <label htmlFor="knowledge-edit-title">
                Judul Dokumen (Title)
                <input
                  id="knowledge-edit-title"
                  type="text"
                  value={editing.title}
                  onChange={(e) => setEditing({ ...editing, title: e.target.value })}
                  required
                />
              </label>

              <label htmlFor="knowledge-edit-file">
                Ganti dengan Berkas Revisi Baru (Opsional — PDF, DOCX, TXT)
                <input
                  id="knowledge-edit-file"
                  type="file"
                  accept=".pdf,.docx,.txt"
                  onChange={handleEditFileChange}
                />
              </label>

              {editFile && (
                <div className="row" style={{ gap: 8 }}>
                  <span className="badge b-blue">Berkas pengganti: {editFile.name} ({(editFile.size / 1024).toFixed(1)} KB)</span>
                  <button type="button" className="btn sm" onClick={() => setEditFile(null)}>Batal ganti berkas</button>
                </div>
              )}

              {!editFile && (
                <label htmlFor="knowledge-edit-content">
                  Isi Teks Pengetahuan (Akan dipotong dan diindeks ulang otomatis saat disimpan)
                  <textarea
                    id="knowledge-edit-content"
                    rows={12}
                    value={editing.content}
                    onChange={(e) => setEditing({ ...editing, content: e.target.value })}
                    placeholder="Masukkan atau perbarui isi materi pengetahuan resmi..."
                  />
                </label>
              )}

              <div className="row mt" style={{ gap: 10, justifyContent: 'flex-end', paddingTop: 12, borderTop: '1px solid var(--line)' }}>
                <button
                  type="button"
                  className="btn"
                  disabled={savingEdit}
                  onClick={() => { setEditing(null); setEditFile(null) }}
                >
                  Batal
                </button>
                <button type="submit" className="btn primary" disabled={savingEdit}>
                  {savingEdit ? <><span className="button-spinner" aria-hidden="true" />Menyimpan & Mengindeks Ulang…</> : 'Simpan & Indeks Ulang'}
                </button>
              </div>
            </form>
          </Card>
        </div>
      ) : selected ? (
        /* =========================================================================
            VIEW MODE 2: DEDICATED DETAIL SCREEN
            ========================================================================= */
        <div>
          <div className="km-view-header">
            <button
              type="button"
              className="km-back-btn"
              onClick={() => setSelected(null)}
            >
              ← Kembali ke Katalog Dokumen
            </button>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span className={statusBadgeClass(selected.status)} style={{ padding: '4px 10px', fontSize: '11px' }}>
                Status: {statusLabel(selected.status)}
              </span>
              <span className="badge b-gray" style={{ padding: '4px 10px', fontSize: '11px', fontFamily: 'var(--font-mono)' }}>
                v{selected.version_no}
              </span>
            </div>
          </div>

          <Card title={`Detail Dokumen: ${selected.title || selected.original_filename}`} wide>
            <div className="kv" style={{ fontSize: '13px' }}>
              <dt>Document ID</dt><dd style={{ fontFamily: 'var(--font-mono)', fontWeight: 600 }}>{selected.document_id}</dd>
              <dt>Judul Dokumen</dt><dd><strong>{selected.title || selected.original_filename}</strong></dd>
              <dt>Nama Berkas Asli</dt><dd>{selected.original_filename}</dd>
              <dt>Format Berkas</dt><dd style={{ fontFamily: 'var(--font-mono)' }}>{selected.mime_type || '-'}</dd>
              <dt>Ukuran Berkas</dt><dd style={{ fontFamily: 'var(--font-mono)' }}>{(selected.file_size / 1024).toFixed(1)} KB</dd>
              <dt>Versi Materi</dt><dd style={{ fontFamily: 'var(--font-mono)' }}>v{selected.version_no}</dd>
              <dt>Status Indeks</dt><dd><span className={statusBadgeClass(selected.status)}>{statusLabel(selected.status)}</span></dd>
              <dt>Potongan Teks (Chunks)</dt><dd><strong style={{ color: 'var(--electric-blue)' }}>{selected.chunk_count} chunk</strong> aktif diindeks AI</dd>
              <dt>Pengunggah</dt><dd>{selected.uploaded_by || '-'} ({selected.uploaded_by_type || '-'})</dd>
              <dt>Waktu Dibuat</dt><dd>{selected.created_at ? new Date(selected.created_at).toLocaleString('id-ID') : '-'}</dd>
              <dt>Waktu Diperbarui</dt><dd>{selected.updated_at ? new Date(selected.updated_at).toLocaleString('id-ID') : '-'}</dd>
              {selected.status === 'failed' && selected.error_message && (
                <><dt>Pesan Kesalahan</dt><dd style={{ color: 'var(--danger)', fontWeight: 600 }}>{selected.error_message}</dd></>
              )}
            </div>

            {selected.content && (
              <div className="mt" style={{ borderTop: '1px solid var(--line)', paddingTop: 16 }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
                  <strong style={{ fontSize: 13, color: 'var(--ink)' }}>Isi Teks Dokumen Terindeks (Knowledge Content):</strong>
                  <button type="button" className="btn sm" onClick={() => copyText(selected.content)}>
                    {copied ? '✓ Teks Tersalin!' : 'Salin Teks'}
                  </button>
                </div>
                <pre
                  className="dump"
                  style={{
                    whiteSpace: 'pre-wrap',
                    maxHeight: 400,
                    background: '#0b1523',
                    border: '1px solid var(--sidebar-border)',
                    padding: '16px',
                    fontSize: '12px',
                    lineHeight: '1.6'
                  }}
                >
                  {selected.content}
                </pre>
              </div>
            )}

            {selected.audit_events && selected.audit_events.length > 0 && (
              <div className="mt" style={{ borderTop: '1px solid var(--line)', paddingTop: 16 }}>
                <strong style={{ display: 'block', fontSize: 13, color: 'var(--ink)', marginBottom: 8 }}>
                  Riwayat Audit Dokumen ({selected.audit_events.length})
                </strong>
                <ul className="timeline">
                  {selected.audit_events.map((ev) => (
                    <li key={ev.audit_id}>
                      <strong>{ev.action}</strong>
                      <div className="t">{ev.occurred_at ? new Date(ev.occurred_at).toLocaleString('id-ID') : ''} · {ev.actor_id} · {ev.correlation_id}</div>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div className="row mt" style={{ gap: 10, justifyContent: 'flex-end', paddingTop: 16, borderTop: '1px solid var(--line)' }}>
              <button type="button" className="btn" onClick={() => setSelected(null)}>
                ← Kembali ke Katalog
              </button>
              <button type="button" className="btn" onClick={() => openEdit(selected.document_id)}>
                Edit Dokumen Ini
              </button>
              {selected.status === 'ready' && (
                <button type="button" className="btn" onClick={() => archiveDoc(selected.document_id)}>
                  Arsipkan
                </button>
              )}
              {selected.status === 'archived' && (
                <button type="button" className="btn primary" onClick={() => restoreDoc(selected.document_id)}>
                  Pulihkan ke Siap
                </button>
              )}
              <button type="button" className="btn danger" onClick={() => askDelete(selected)}>
                Hapus Dokumen
              </button>
              {selected.status === 'failed' && (
                <button type="button" className="btn primary" onClick={() => { retry(selected.document_id); setSelected(null) }}>
                  Coba Lagi Proses
                </button>
              )}
            </div>
          </Card>
        </div>
      ) : (
        /* =========================================================================
            VIEW MODE 3: MAIN CATALOG DASHBOARD & TABLE
            ========================================================================= */
        <>
          {/* Top bar with quick title & toggle create button */}
          <div className="km-topbar">
            <div className="km-topbar-copy">
              <h2>Knowledge Base Manager</h2>
              <p>Kelola dokumen referensi, siklus versi artikel (Draft → Review → Published → Archived), dan uji retrieval AI secara langsung.</p>
            </div>
            {workspaceTab === 'documents' && (
              <button
                type="button"
                className="btn primary"
                onClick={() => setShowCreate(!showCreate)}
              >
                {showCreate ? 'Tutup Formulir Input' : '+ Tambah Knowledge Base Baru'}
              </button>
            )}
            {workspaceTab === 'articles' && canAuthorArticles && (
              <button
                type="button"
                className="btn primary"
                onClick={() => setShowCreateArticle((v) => !v)}
              >
                {showCreateArticle ? 'Tutup Form Artikel' : '+ Buat Artikel Draft'}
              </button>
            )}
          </div>

          <div className="km-section-tabs">
            <button
              type="button"
              className={`km-tab-btn ${workspaceTab === 'documents' ? 'active' : ''}`}
              onClick={() => setWorkspaceTab('documents')}
            >
              Dokumen Unggahan ({documents.length})
            </button>
            <button
              type="button"
              className={`km-tab-btn ${workspaceTab === 'articles' ? 'active' : ''}`}
              onClick={() => setWorkspaceTab('articles')}
            >
              Artikel &amp; Siklus Versi ({articles.length})
            </button>
            <button
              type="button"
              className={`km-tab-btn ${workspaceTab === 'retrieval' ? 'active' : ''}`}
              onClick={() => setWorkspaceTab('retrieval')}
            >
              Uji Retrieval &amp; Sitasi
            </button>
          </div>

          {workspaceTab === 'articles' ? (
            <>
              {!canAuthorArticles && (
                <p className="alert info">
                  Mode baca: hanya peran <strong>knowledge_manager</strong> (izin <code>knowledge.write</code>) yang dapat membuat atau mempublikasikan versi artikel.
                </p>
              )}

              {showCreateArticle && canAuthorArticles && (
                <div className="km-card" style={{ borderColor: 'var(--electric-blue)' }}>
                  <div className="km-card-header">
                    <div>
                      <h3 className="km-card-title">Buat Artikel Pengetahuan Baru (Draft v1)</h3>
                      <p className="km-card-sub">Artikel dimulai sebagai DRAFT dan baru aktif di retrieval AI setelah melalui Review dan Publikasi.</p>
                    </div>
                  </div>
                  <form className="form" onSubmit={createDraftArticle}>
                    <label>Judul Artikel
                      <input
                        type="text"
                        value={newArticle.title}
                        onChange={(e) => setNewArticle({ ...newArticle, title: e.target.value })}
                        placeholder="Contoh: Kebijakan Biaya Transfer Antarbank"
                        required
                      />
                    </label>
                    <div className="form2">
                      <label>Bahasa
                        <select value={newArticle.language} onChange={(e) => setNewArticle({ ...newArticle, language: e.target.value })}>
                          <option value="id">Indonesia (id)</option>
                          <option value="en">English (en)</option>
                        </select>
                      </label>
                      <label>Level Akses
                        <select value={newArticle.access_level} onChange={(e) => setNewArticle({ ...newArticle, access_level: e.target.value })}>
                          <option value="CUSTOMER">CUSTOMER (Publik Pelanggan)</option>
                          <option value="PUBLIC">PUBLIC</option>
                          <option value="INTERNAL">INTERNAL (Hanya Staf)</option>
                        </select>
                      </label>
                    </div>
                    <label>Berlaku Sampai (BR-KM-01 wajib)
                      <input
                        type="date"
                        value={newArticle.expires_at}
                        onChange={(e) => setNewArticle({ ...newArticle, expires_at: e.target.value })}
                        required
                      />
                    </label>
                    <label>Isi Artikel (Versi 1)
                      <textarea
                        rows={6}
                        value={newArticle.body}
                        onChange={(e) => setNewArticle({ ...newArticle, body: e.target.value })}
                        placeholder="Tuliskan isi kebijakan resmi di sini..."
                        required
                      />
                    </label>
                    <div className="row" style={{ justifyContent: 'flex-end' }}>
                      <button type="button" className="btn" onClick={() => setShowCreateArticle(false)}>Batal</button>
                      <button type="submit" className="btn primary" disabled={articleBusy === 'create'}>
                        {articleBusy === 'create' ? 'Menyimpan...' : 'Simpan sebagai Draft'}
                      </button>
                    </div>
                  </form>
                </div>
              )}

              <div className="split">
                <div className="km-card">
                  <div className="km-card-header">
                    <div>
                      <h3 className="km-card-title">Daftar Artikel Pengetahuan ({articles.length})</h3>
                      <p className="km-card-sub">Klik artikel untuk meninjau versi immutable, transisi status, dan riwayat audit.</p>
                    </div>
                    <button type="button" className="btn sm" onClick={loadArticles} disabled={articlesLoading}>
                      {articlesLoading ? 'Memuat...' : '↻ Muat Ulang'}
                    </button>
                  </div>
                  <div className="km-filter-pills" style={{ marginBottom: 12 }}>
                    {['all', 'DRAFT', 'IN_REVIEW', 'PUBLISHED', 'ARCHIVED', 'EXPIRED'].map((st) => (
                      <button
                        key={st}
                        type="button"
                        className={`km-pill ${articleStatusFilter === st ? 'active' : ''}`}
                        onClick={() => setArticleStatusFilter(st)}
                      >
                        {st === 'all' ? 'Semua' : st}
                      </button>
                    ))}
                  </div>
                  <div style={{ overflowX: 'auto' }}>
                    <table className="tbl">
                      <thead>
                        <tr>
                          <th>Judul</th>
                          <th>Akses</th>
                          <th>Status</th>
                          <th>Versi</th>
                        </tr>
                      </thead>
                      <tbody>
                        {articles.length === 0 ? (
                          <tr><td colSpan="4"><Empty text="Belum ada artikel untuk filter ini." /></td></tr>
                        ) : (
                          articles.map((a) => (
                            <tr
                              key={a.article_id}
                              className={`clickable ${selectedArticle?.article_id === a.article_id ? 'sel' : ''}`}
                              onClick={() => openArticleDetail(a.article_id)}
                            >
                              <td><strong>{a.title}</strong><div style={{ fontSize: 11, color: 'var(--muted)' }}>{a.article_id}</div></td>
                              <td><span className="badge b-gray">{a.access_level}</span></td>
                              <td><span className={articleBadgeClass(a.effective_status)}>{a.effective_status}</span></td>
                              <td style={{ fontFamily: 'var(--font-mono)' }}>v{a.current_version_no} ({a.version_count})</td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>
                </div>

                <div className="km-card">
                  {!selectedArticle ? (
                    <Empty text="Pilih artikel di kiri untuk mengelola versi dan transisi publikasi." />
                  ) : (
                    <div className="form">
                      <div className="km-card-header" style={{ marginBottom: 4 }}>
                        <div>
                          <h3 className="km-card-title">{selectedArticle.title}</h3>
                          <p className="km-card-sub">
                            {selectedArticle.article_id} · {selectedArticle.access_level} · {selectedArticle.language}
                          </p>
                        </div>
                        <span className={articleBadgeClass(selectedArticle.effective_status)}>{selectedArticle.effective_status}</span>
                      </div>

                      <div className="km-version-list">
                        {(selectedArticle.versions || []).map((v) => (
                          <div key={v.version_id} className={`km-version-item ${v.is_current ? 'is-current' : ''}`}>
                            <div className="row" style={{ justifyContent: 'space-between' }}>
                              <div className="row">
                                <strong>v{v.version_no}</strong>
                                <span className={articleBadgeClass(v.status)}>{v.status}</span>
                                {v.is_current && <span className="badge b-blue">Aktif</span>}
                                {v.is_expired && <span className="badge b-red">Kedaluwarsa</span>}
                              </div>
                              <span style={{ fontSize: 11, color: 'var(--muted)', fontFamily: 'var(--font-mono)' }}>
                                {v.version_id}
                              </span>
                            </div>
                            <p style={{ margin: '8px 0', fontSize: 12, whiteSpace: 'pre-wrap' }}>{v.body}</p>
                            <div style={{ fontSize: 11, color: 'var(--muted)' }}>
                              Kedaluwarsa: {v.expires_at ? new Date(v.expires_at).toLocaleString('id-ID') : '-'}
                            </div>
                            {canAuthorArticles && (v.allowed_transitions || []).length > 0 && (
                              <div className="row" style={{ marginTop: 8 }}>
                                {v.allowed_transitions.includes('IN_REVIEW') && (
                                  <button
                                    type="button"
                                    className="btn sm"
                                    disabled={!!articleBusy}
                                    onClick={() => transitionVersion(selectedArticle.article_id, v.version_id, 'IN_REVIEW')}
                                  >
                                    Ajukan Review
                                  </button>
                                )}
                                {v.allowed_transitions.includes('PUBLISHED') && (
                                  <button
                                    type="button"
                                    className="btn sm primary"
                                    disabled={!!articleBusy || v.is_expired}
                                    onClick={() => transitionVersion(selectedArticle.article_id, v.version_id, 'PUBLISHED')}
                                  >
                                    Publikasikan
                                  </button>
                                )}
                                {v.allowed_transitions.includes('DRAFT') && (
                                  <button
                                    type="button"
                                    className="btn sm"
                                    disabled={!!articleBusy}
                                    onClick={() => transitionVersion(selectedArticle.article_id, v.version_id, 'DRAFT')}
                                  >
                                    Kembalikan ke Draft
                                  </button>
                                )}
                                {v.allowed_transitions.includes('ARCHIVED') && (
                                  <button
                                    type="button"
                                    className="btn sm danger"
                                    disabled={!!articleBusy}
                                    onClick={() => transitionVersion(selectedArticle.article_id, v.version_id, 'ARCHIVED')}
                                  >
                                    Arsipkan
                                  </button>
                                )}
                              </div>
                            )}
                          </div>
                        ))}
                      </div>

                      {canAuthorArticles && (
                        <form className="form" onSubmit={addDraftVersion} style={{ paddingTop: 12, borderTop: '1px solid var(--line)' }}>
                          <h4 style={{ margin: 0, fontSize: 13 }}>Tambah Versi Revisi Baru (Draft)</h4>
                          <label>Berlaku Sampai
                            <input type="date" value={newVersionExpiry} onChange={(e) => setNewVersionExpiry(e.target.value)} required />
                          </label>
                          <label>Isi Versi Baru
                            <textarea rows={4} value={newVersionBody} onChange={(e) => setNewVersionBody(e.target.value)} required />
                          </label>
                          <div className="row" style={{ justifyContent: 'flex-end' }}>
                            <button type="submit" className="btn primary sm" disabled={articleBusy === 'version'}>
                              {articleBusy === 'version' ? 'Menyimpan...' : '+ Buat Versi Draft Baru'}
                            </button>
                          </div>
                        </form>
                      )}

                      <div style={{ paddingTop: 12, borderTop: '1px solid var(--line)' }}>
                        <strong style={{ display: 'block', fontSize: 12, marginBottom: 6 }}>
                          Riwayat Audit Artikel ({(selectedArticle.audit_events || []).length})
                        </strong>
                        {!(selectedArticle.audit_events || []).length ? (
                          <Empty text="Belum ada riwayat audit artikel pada sesi ini." />
                        ) : (
                          <ul className="timeline">
                            {selectedArticle.audit_events.map((ev) => (
                              <li key={ev.audit_id}>
                                <strong>{ev.action}</strong>
                                <div className="t">{ev.occurred_at ? new Date(ev.occurred_at).toLocaleString('id-ID') : ''} · {ev.actor_id}</div>
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </>
          ) : workspaceTab === 'retrieval' ? (
            <div className="km-card">
              <div className="km-card-header">
                <div>
                  <h3 className="km-card-title">Uji Retrieval &amp; Provenansi Sitasi</h3>
                  <p className="km-card-sub">Simulasikan pencarian knowledge base untuk memverifikasi sumber, versi, skor relevansi, dan pemisahan materi publik vs internal.</p>
                </div>
              </div>
              <form className="form" onSubmit={runRetrievalTest}>
                <label>Pertanyaan / Kata Kunci Uji
                  <input
                    type="text"
                    value={testQuery}
                    onChange={(e) => setTestQuery(e.target.value)}
                    placeholder="Contoh: berapa biaya transfer internasional?"
                    required
                  />
                </label>
                <div className="form2">
                  <label>Bahasa
                    <select value={testLang} onChange={(e) => setTestLang(e.target.value)}>
                      <option value="id">Indonesia (id)</option>
                      <option value="en">English (en)</option>
                    </select>
                  </label>
                  <label>Simulasi Audiens
                    <select value={testAudience} onChange={(e) => setTestAudience(e.target.value)}>
                      <option value="customer">Simulasi Pelanggan (Publik / Customer Only)</option>
                      <option value="internal">Simulasi Staf Internal (Termasuk Materi INTERNAL)</option>
                    </select>
                  </label>
                </div>
                <div className="row">
                  <button type="submit" className="btn primary" disabled={testRunning}>
                    {testRunning ? 'Mencari...' : 'Jalankan Uji Retrieval'}
                  </button>
                </div>
              </form>

              {testResult && (
                <div className="mt" style={{ paddingTop: 14, borderTop: '1px solid var(--line)' }}>
                  {testResult.zero_result ? (
                    <p className="alert info">
                      <strong>Zero-Result (Knowledge Gap Terdeteksi):</strong> Tidak ada artikel terpublikasi atau dokumen berstatus Siap yang cocok dengan kueri ini.
                    </p>
                  ) : (
                    <div className="grid">
                      {(testResult.results || []).map((r, idx) => (
                        <div key={`${r.article_id || r.document_id}-${idx}`} className="km-retrieval-card">
                          <div className="row" style={{ justifyContent: 'space-between' }}>
                            <div className="row">
                              <span className={`badge ${r.source_type === 'article' ? 'b-violet' : 'b-blue'}`}>
                                {r.source_type === 'article' ? 'Artikel' : 'Dokumen'}
                              </span>
                              <strong>{r.title}</strong>
                            </div>
                            <span className="badge b-green">Skor: {r.score}</span>
                          </div>
                          <div style={{ fontSize: 11, color: 'var(--muted)', fontFamily: 'var(--font-mono)', margin: '6px 0' }}>
                            {r.source_type === 'article'
                              ? `article_id=${r.article_id} · version_id=${r.version_id} · ref=${r.passage_ref}`
                              : `document_id=${r.document_id} · v${r.version_no} · ref=${r.passage_ref}`}
                          </div>
                          <p style={{ margin: 0, fontSize: 12, whiteSpace: 'pre-wrap' }}>{r.body}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          ) : (
            <>

          {/* KPI / Stats Overview Row */}
          <div className="km-stats-row">
            <div className="km-stat-box">
              <span className="km-stat-label">Total Dokumen</span>
              <span className="km-stat-value">{totalDocs}</span>
              <span className="km-stat-meta">Materi terdaftar di sistem</span>
            </div>
            <div className="km-stat-box">
              <span className="km-stat-label">Dokumen Siap (Ready)</span>
              <span className="km-stat-value" style={{ color: 'var(--success)' }}>{readyDocs}</span>
              <span className="km-stat-meta">Aktif untuk retrieval AI</span>
            </div>
            <div className="km-stat-box">
              <span className="km-stat-label">Total Potongan (Chunks)</span>
              <span className="km-stat-value" style={{ color: 'var(--electric-blue)' }}>{totalChunks}</span>
              <span className="km-stat-meta">Unit vektor & teks terindeks</span>
            </div>
            <div className="km-stat-box">
              <span className="km-stat-label">Total Kapasitas</span>
              <span className="km-stat-value">{totalSizeFormatted}</span>
              <span className="km-stat-meta">Ukuran dokumen tersimpan</span>
            </div>
          </div>

          {/* Panel Tambah Knowledge Baru (Expandable Drawer) */}
          {showCreate && (
            <div className="km-card" style={{ borderColor: 'var(--electric-blue)' }}>
              <div className="km-card-header">
                <div>
                  <h3 className="km-card-title">Tambah Materi Knowledge Base</h3>
                  <p className="km-card-sub">Pilih metode penambahan: unggah berkas PDF/DOCX/TXT atau tulis dokumen teks langsung.</p>
                </div>
                <div className="km-tabs">
                  <button
                    type="button"
                    className={`km-tab-btn ${createMode === 'upload' ? 'active' : ''}`}
                    onClick={() => setCreateMode('upload')}
                  >
                    Unggah Berkas File
                  </button>
                  <button
                    type="button"
                    className={`km-tab-btn ${createMode === 'write' ? 'active' : ''}`}
                    onClick={() => setCreateMode('write')}
                  >
                    Tulis Teks Langsung
                  </button>
                </div>
              </div>

              {createMode === 'upload' ? (
                <form className="form" onSubmit={upload}>
                  <div
                    className={`km-dropzone ${isDragOver ? 'drag-active' : ''}`}
                    onDragOver={(e) => { e.preventDefault(); setIsDragOver(true) }}
                    onDragLeave={() => setIsDragOver(false)}
                    onDrop={handleDrop}
                    onClick={() => fileInputRef.current?.click()}
                  >
                    <input
                      ref={fileInputRef}
                      id="knowledge-document-file"
                      type="file"
                      accept=".pdf,.docx,.txt"
                      style={{ display: 'none' }}
                      onChange={handleFileChange}
                    />
                    <div className="km-dropzone-icon">📁</div>
                    <h4>Tarik & lepas berkas ke sini, atau klik untuk memilih</h4>
                    <p>Mendukung format berkas <strong>PDF, DOCX, dan TXT</strong> (maksimal 10 MB).</p>
                  </div>

                  {uploadFile && (
                    <div className="km-file-preview">
                      <div>
                        <strong>{uploadName}</strong>
                        <span style={{ marginLeft: 8, fontSize: 11, color: 'var(--muted)' }}>
                          ({(uploadSize / 1024).toFixed(1)} KB)
                        </span>
                      </div>
                      <button type="button" className="btn sm danger" onClick={clearFile}>Batalkan</button>
                    </div>
                  )}

                  <div className="row mt" style={{ justifyContent: 'flex-end', gap: 10 }}>
                    <button type="button" className="btn" onClick={() => setShowCreate(false)}>Tutup</button>
                    <button type="submit" className="btn primary" disabled={uploading || !uploadFile}>
                      {uploading ? <><span className="button-spinner" aria-hidden="true" />Memproses & Mengindeks…</> : 'Unggah & Indeks ke AI'}
                    </button>
                  </div>
                </form>
              ) : (
                <form className="form" onSubmit={handleDirectSubmit}>
                  <label htmlFor="direct-kb-title">
                    Judul Pengetahuan (Title)
                    <input
                      id="direct-kb-title"
                      type="text"
                      placeholder="Contoh: Prosedur Pengembalian Dana & Ganti Metode Pembayaran"
                      value={directTitle}
                      onChange={(e) => setDirectTitle(e.target.value)}
                      required
                    />
                  </label>

                  <label htmlFor="direct-kb-content">
                    Isi Teks Pengetahuan (Content)
                    <textarea
                      id="direct-kb-content"
                      rows={8}
                      placeholder="Tuliskan materi kebijakan, SOP, atau panduan secara rinci di sini. Teks ini akan otomatis dipotong (chunking) dan diindeks agar langsung dapat dijawab oleh AI..."
                      value={directContent}
                      onChange={(e) => setDirectContent(e.target.value)}
                      required
                    />
                  </label>

                  <div className="row mt" style={{ justifyContent: 'flex-end', gap: 10 }}>
                    <button type="button" className="btn" onClick={() => setShowCreate(false)}>Tutup</button>
                    <button type="submit" className="btn primary" disabled={directSubmitting || !directTitle.trim() || !directContent.trim()}>
                      {directSubmitting ? <><span className="button-spinner" aria-hidden="true" />Menyimpan & Mengindeks…</> : 'Simpan & Indeks ke AI'}
                    </button>
                  </div>
                </form>
              )}
            </div>
          )}

          {/* Main Document Catalog Card */}
          <div className="km-card">
            <div className="km-card-header">
              <div>
                <h3 className="km-card-title">Katalog Dokumen Pengetahuan ({filteredDocs.length} dari {documents.length})</h3>
                <p className="km-card-sub">Seluruh materi yang berstatus Siap digunakan oleh AI Customer Service dalam proses knowledge retrieval.</p>
              </div>
              <button className="btn sm" onClick={load} disabled={loading}>
                {loading ? 'Menyinkronkan...' : '↻ Muat Ulang'}
              </button>
            </div>

            {/* Filter & Live Search Controls */}
            <div className="km-controls">
              <div className="km-search-box">
                <span className="km-search-icon">🔍</span>
                <input
                  type="text"
                  placeholder="Cari berdasarkan judul, nama file, atau pengunggah..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                />
              </div>
              <div className="km-filter-pills">
                <button
                  type="button"
                  className={`km-pill ${statusFilter === 'all' ? 'active' : ''}`}
                  onClick={() => setStatusFilter('all')}
                >
                  Semua ({documents.length})
                </button>
                <button
                  type="button"
                  className={`km-pill ${statusFilter === 'ready' ? 'active' : ''}`}
                  onClick={() => setStatusFilter('ready')}
                >
                  Siap ({documents.filter((d) => d.status === 'ready').length})
                </button>
                <button
                  type="button"
                  className={`km-pill ${statusFilter === 'processing' ? 'active' : ''}`}
                  onClick={() => setStatusFilter('processing')}
                >
                  Memproses ({documents.filter((d) => d.status === 'processing').length})
                </button>
                <button
                  type="button"
                  className={`km-pill ${statusFilter === 'failed' ? 'active' : ''}`}
                  onClick={() => setStatusFilter('failed')}
                >
                  Gagal ({documents.filter((d) => d.status === 'failed').length})
                </button>
                <button
                  type="button"
                  className={`km-pill ${statusFilter === 'archived' ? 'active' : ''}`}
                  onClick={() => setStatusFilter('archived')}
                >
                  Diarsipkan ({documents.filter((d) => d.status === 'archived').length})
                </button>
              </div>
            </div>

            {/* Full-width Table */}
            <div style={{ overflowX: 'auto' }}>
              <table className="tbl">
                <thead>
                  <tr>
                    <th>Judul & Berkas Dokumen</th>
                    <th>Ukuran</th>
                    <th>Versi</th>
                    <th>Status</th>
                    <th>Potongan Teks</th>
                    <th>Pengunggah</th>
                    <th>Waktu Diperbarui</th>
                    <th style={{ textAlign: 'right', minWidth: '160px' }}>Aksi</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredDocs.length === 0 ? (
                    <tr>
                      <td colSpan="8">
                        <Empty text={documents.length === 0 ? 'Belum ada dokumen pengetahuan. Klik tombol "+ Tambah Knowledge Base Baru" di atas untuk menambahkan.' : 'Tidak ada dokumen yang cocok dengan filter pencarian.'} />
                      </td>
                    </tr>
                  ) : (
                    filteredDocs.map((d) => (
                      <tr key={d.document_id}>
                        <td style={{ verticalAlign: 'middle' }}>
                          <strong style={{ color: 'var(--ink)' }}>{d.title || d.original_filename}</strong>
                          <div style={{ fontSize: 11, color: 'var(--muted)', marginTop: 2 }}>
                            {d.original_filename && d.original_filename !== d.title ? `${d.original_filename} • ` : ''}
                            <span style={{ fontFamily: 'var(--font-mono)' }}>{d.mime_type || '-'}</span>
                          </div>
                        </td>
                        <td style={{ fontFamily: 'var(--font-mono)', verticalAlign: 'middle' }}>{(d.file_size / 1024).toFixed(1)} KB</td>
                        <td style={{ fontFamily: 'var(--font-mono)', verticalAlign: 'middle' }}>v{d.version_no}</td>
                        <td style={{ verticalAlign: 'middle' }}><span className={statusBadgeClass(d.status)}>{statusLabel(d.status)}</span></td>
                        <td style={{ fontFamily: 'var(--font-mono)', fontWeight: 600, verticalAlign: 'middle' }}>{d.chunk_count} chunk</td>
                        <td style={{ verticalAlign: 'middle' }}><span style={{ color: 'var(--ink-soft)' }}>{d.uploaded_by || '-'}</span></td>
                        <td style={{ color: 'var(--muted)', fontSize: 11, verticalAlign: 'middle', whiteSpace: 'nowrap' }}>
                          {d.created_at ? new Date(d.created_at).toLocaleString('id-ID') : '-'}
                        </td>
                        <td style={{ textAlign: 'right', verticalAlign: 'middle' }}>
                          <div className="row" style={{ gap: 6, justifyContent: 'flex-end', flexWrap: 'nowrap' }}>
                            {d.status === 'failed' && (
                              <button type="button" className="btn sm primary" onClick={() => retry(d.document_id)}>Coba Lagi</button>
                            )}
                            {d.status === 'ready' && (
                              <button type="button" className="btn sm" onClick={() => archiveDoc(d.document_id)}>Arsipkan</button>
                            )}
                            {d.status === 'archived' && (
                              <button type="button" className="btn sm primary" onClick={() => restoreDoc(d.document_id)}>Pulihkan</button>
                            )}
                            <button
                              type="button"
                              className="btn sm"
                              style={{ height: '26px', minHeight: '26px', padding: '0 10px', fontSize: '11px', fontWeight: 600 }}
                              onClick={() => openDetail(d.document_id)}
                            >
                              Detail
                            </button>
                            <button
                              type="button"
                              className="btn sm"
                              style={{ height: '26px', minHeight: '26px', padding: '0 10px', fontSize: '11px', fontWeight: 600 }}
                              onClick={() => openEdit(d.document_id)}
                            >
                              Edit
                            </button>
                            <button
                              type="button"
                              className="btn sm danger"
                              style={{ height: '26px', minHeight: '26px', padding: '0 10px', fontSize: '11px', fontWeight: 600 }}
                              onClick={() => askDelete(d)}
                            >
                              Hapus
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
          </>
          )}
        </>
      )}

      {/* =========================================================================
          GLOBAL MODAL: CENTERED PROMINENT DELETE CONFIRMATION DIALOG
          ========================================================================= */}
      {confirmDelete && (
        <div className="km-modal-overlay" onClick={() => !deleting && setConfirmDelete(null)}>
          <div className="km-modal-dialog" onClick={(e) => e.stopPropagation()}>
            <div className="km-modal-header">
              <div className="km-modal-icon-danger">⚠️</div>
              <div>
                <h3 className="km-modal-title">Konfirmasi Hapus Dokumen</h3>
                <p className="km-modal-sub">Tindakan ini akan menghapus materi dari AI Agent</p>
              </div>
            </div>
            <div className="km-modal-body">
              <p>
                Apakah Anda yakin ingin menghapus materi pengetahuan{' '}
                <strong>"{confirmDelete.title || confirmDelete.original_filename}"</strong>?
              </p>
              <div className="km-modal-alert">
                Seluruh <strong>{confirmDelete.chunk_count || 0} potongan teks (chunks)</strong> dan data embedding vektor dokumen ini akan dihapus secara permanen dari pencarian chatbot AI.
              </div>
            </div>
            <div className="km-modal-actions">
              <button
                type="button"
                className="btn"
                disabled={deleting}
                onClick={() => setConfirmDelete(null)}
              >
                Batal
              </button>
              <button
                type="button"
                className="btn danger"
                disabled={deleting}
                onClick={executeDelete}
              >
                {deleting ? 'Menghapus…' : 'Ya, Hapus Dokumen'}
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  )
}

export default KnowledgeManager
