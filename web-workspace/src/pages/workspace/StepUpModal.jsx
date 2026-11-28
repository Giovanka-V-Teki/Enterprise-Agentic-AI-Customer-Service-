import React, { useState } from 'react'
import { req } from '../../api.js'

export default function StepUpModal({ conversationId, requiredAssurance = 'AL2', onClose, onVerified }) {
  const [challenge, setChallenge] = useState(null)
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function sendCode() {
    setBusy(true); setError('')
    try {
      const result = await req('/api/v1/channels/email/step-up/challenge', {
        method: 'POST', body: { conversation_id: conversationId, purpose: requiredAssurance === 'AL3' ? 'HIGH_RISK' : 'SENSITIVE_REQUEST' },
      })
      setChallenge(result)
    } catch (err) { setError(err.message || 'Verification message could not be sent.') }
    finally { setBusy(false) }
  }

  async function verify(event) {
    event.preventDefault(); setBusy(true); setError('')
    try {
      const result = await req('/api/v1/channels/email/step-up/verify', {
        method: 'POST', body: { conversation_id: conversationId, challenge_id: challenge.challenge_id, purpose: 'SENSITIVE_REQUEST', code },
      })
      if (result.verified) onVerified(result.assurance_level)
      else setError(`Code did not match. ${result.attempts_remaining} attempts remaining.`)
    } catch (err) { setError(err.message || 'Code could not be verified.') }
    finally { setBusy(false) }
  }

  return <div className="email-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}>
    <section className="email-stepup-modal" role="dialog" aria-modal="true" aria-labelledby="email-stepup-title">
      <button className="email-modal-close" type="button" aria-label="Close verification" onClick={onClose}>×</button>
      <span className="email-eyebrow">ACCOUNT SECURITY · {requiredAssurance}</span>
      <h2 id="email-stepup-title">Verify this email session</h2>
      <p>A one time code will be sent to the verified email address attached to this conversation.</p>
      {!challenge ? <button className="btn primary" type="button" disabled={busy} onClick={sendCode}>{busy ? 'Sending…' : 'Send verification code'}</button> : <form onSubmit={verify}>
        <label htmlFor="email-otp">Six digit code</label><input id="email-otp" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required value={code} onChange={(e) => setCode(e.target.value)} />
        <button className="btn primary" type="submit" disabled={busy || code.length !== 6}>{busy ? 'Checking…' : 'Verify email session'}</button>
      </form>}
      {error && <p className="email-inline-error" role="alert">{error}</p>}
      <small>Codes expire in five minutes and are never added to the conversation transcript.</small>
    </section>
  </div>
}
