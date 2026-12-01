import React, { useEffect, useRef, useState } from 'react'

export function RefreshBtn({
  onRefresh,
  label = 'Muat Ulang',
  loadingLabel = 'Memuat...',
  doneLabel = 'Diperbarui',
  className = 'btn sm',
  disabled = false,
  ...rest
}) {
  const [state, setState] = useState('idle') // 'idle' | 'loading' | 'done'
  const timerRef = useRef(null)

  useEffect(() => () => { if (timerRef.current) clearTimeout(timerRef.current) }, [])

  const handleClick = async () => {
    if (state === 'loading' || disabled) return
    if (timerRef.current) clearTimeout(timerRef.current)
    setState('loading')
    try {
      await Promise.resolve(onRefresh?.())
      setState('done')
      timerRef.current = setTimeout(() => setState('idle'), 2000)
    } catch {
      setState('idle')
    }
  }

  return (
    <button
      type="button"
      className={className}
      disabled={disabled || state === 'loading'}
      onClick={handleClick}
      style={
        state === 'done'
          ? { borderColor: '#027a48', color: '#027a48', background: '#ecfdf3', whiteSpace: 'nowrap' }
          : { whiteSpace: 'nowrap' }
      }
      {...rest}
    >
      {state === 'loading' ? `↻ ${loadingLabel}` : state === 'done' ? `✓ ${doneLabel}` : `↻ ${label}`}
    </button>
  )
}

export function StatePanel({ title, children }) { return <section className="state-panel" role="status"><h2>{title}</h2><p>{children}</p></section> }

export function Card({ title, sub, children, wide }) {
  return (
    <div className="card" style={wide ? { gridColumn: '1 / -1' } : undefined}>
      {title && <h3>{title}</h3>}
      {sub && <p className="sub">{sub}</p>}
      {children}
    </div>
  )
}

export function Err({ e, onClose }) {
  if (!e) return null
  return <p className="alert err">{e.message || String(e)}{onClose && <button className="btn sm" style={{ marginLeft: 10 }} onClick={onClose}>Tutup</button>}</p>
}

export function Empty({ text }) { return <div className="empty">{text}</div> }

export function Json({ data }) { return <pre className="dump">{JSON.stringify(data, null, 2)}</pre> }

export function Sev({ v }) {
  const cls = v === 'CRITICAL' ? 'b-red' : v === 'HIGH' ? 'b-amber' : v === 'MEDIUM' ? 'b-blue' : 'b-green'
  return <span className={`badge ${cls}`}>{v || '-'}</span>
}

export function StateBadge({ v }) {
  const s = String(v || '')
  const cls = /EXPIRED|FAILED|DENIED|REJECT|BLOCK|REOPENED/.test(s) ? 'b-red'
    : /AWAITING_EXECUTION/.test(s) ? 'b-blue'
    : /NOT_EXECUTED/.test(s) ? 'b-gray'
    : /CLOSED|SENT|ACCEPTED|EXECUTED|GRANTED/.test(s) ? 'b-green'
    : /BREACHED|OPEN|QUEUED|PENDING|RUNNING|AT_RISK/.test(s) ? 'b-amber'
    : 'b-gray'
  return <span className={`badge ${cls}`}>{s || '-'}</span>
}
