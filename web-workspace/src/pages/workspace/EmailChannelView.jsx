import React, { useRef, useState } from 'react'
import { useEmailChannel } from '../../hooks/useEmailChannel.js'
import { RefreshBtn } from '../../shared/ui.jsx'
import StepUpModal from './StepUpModal.jsx'

function bytesToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result).split(',')[1] || '')
    reader.onerror = () => reject(new Error(`Could not read ${file.name}`))
    reader.readAsDataURL(file)
  })
}

export default function EmailChannelView() {
  const channel = useEmailChannel()
  const formRef = useRef(null)
  const [showModal, setShowModal] = useState(false)
  const [requiredAssurance, setRequiredAssurance] = useState('AL2')
  const [attachmentNames, setAttachmentNames] = useState([])
  const [verificationNotice, setVerificationNotice] = useState('')

  async function submit(event) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const files = [...(event.currentTarget.elements.namedItem('attachments')?.files || [])]
    const attachments = await Promise.all(files.filter((file) => file.size > 0).map(async (file) => ({
      filename: file.name, content_type: file.type || 'application/octet-stream', size_bytes: file.size,
      content_base64: await bytesToBase64(file),
    })))
    try {
      const response = await channel.sendInbound({
        from: form.get('from'), subject: form.get('subject'), body: form.get('body'), attachments,
        provider_message_id: `sim-${crypto.randomUUID()}`,
      })
      if (response.requires_step_up) { setRequiredAssurance(response.required_assurance || 'AL2'); setShowModal(true) }
      formRef.current?.reset(); setAttachmentNames([])
    } catch { /* useEmailChannel exposes the API error */ }
  }

  return <div className="email-channel-page">
    <header className="email-channel-heading">
      <div><span className="email-eyebrow">CONVERSATION CHANNEL · 04</span><h2>Email inbox</h2><p>One timeline for customer email, replies and verification state.</p></div>
      <a className="email-mailpit-link" href="http://localhost:8025" target="_blank" rel="noreferrer"><span className="email-live-dot" />Open Mailpit <span aria-hidden="true">↗</span></a>
    </header>
    <div className="email-channel-grid">
      <aside className="email-thread-list" aria-label="Email conversations">
        <div className="email-panel-heading"><div><span className="email-eyebrow">INBOX</span><h3>Recent threads</h3></div><RefreshBtn onRefresh={() => channel.refreshThreads()} label="Muat Ulang" aria-label="Refresh inbox" /></div>
        {channel.threads.length ? channel.threads.map((thread) => <button type="button" key={thread.conversation_id} className={`email-thread-item${channel.activeThread?.conversation_id === thread.conversation_id ? ' is-selected' : ''}`} onClick={() => channel.openThread(thread.conversation_id)}>
          <span className="email-thread-icon" aria-hidden="true">@</span><span><strong>{thread.conversation_id}</strong><small>{new Date(thread.last_activity_at).toLocaleString()}</small></span><span className="email-channel-badge">EMAIL</span>
        </button>) : <p className="email-empty">New email conversations will appear here.</p>}
      </aside>

      <section className="email-thread-detail" aria-label="Selected email conversation">
        <div className="email-panel-heading email-detail-heading"><div><span className="email-eyebrow">UNIFIED CONVERSATION</span><h3>{channel.activeThread?.conversation_id || 'Select an email thread'}</h3></div><span className={`email-assurance-badge ${channel.assurance.toLowerCase()}`}>ASSURANCE <b>{channel.assurance}</b></span></div>
        <div className="email-timeline" aria-live="polite">
          {channel.activeThread?.messages?.map((message) => <article key={message.message_id} className={`email-message ${message.direction.toLowerCase()}`}>
            <div className="email-message-meta"><span className="email-channel-badge">{message.channel}</span><strong>{message.sender_identifier}</strong><time>{new Date(message.timestamp).toLocaleString()}</time></div>
            <h4>{message.subject}</h4><p>{message.content}</p>
            {message.attachments?.length > 0 && <ul className="email-attachments">{message.attachments.map((file) => <li key={`${message.message_id}-${file.filename}`}><span aria-hidden="true">↳</span> {file.filename} <small>{file.content_type} · {Math.ceil(file.size_bytes / 1024)} KB</small></li>)}</ul>}
          </article>)}
          {!channel.activeThread?.messages?.length && <div className="email-timeline-empty"><span className="email-empty-mark">@</span><p>Choose a thread or send a simulator email to start a conversation.</p></div>}
        </div>
        {channel.result && <p className={`email-delivery-state ${channel.result.reply_delivery}`} role="status">{channel.result.reply_delivery === 'sent' ? 'Reply delivered to SMTP.' : 'Reply saved, but SMTP delivery failed.'} <a href="http://localhost:8025" target="_blank" rel="noreferrer">Inspect in Mailpit</a></p>}
        {verificationNotice && <p className="email-delivery-state sent" role="status">{verificationNotice}</p>}
        {channel.error && <p className="email-inline-error" role="alert">{channel.error}</p>}
      </section>

      <aside className="email-simulator-panel">
        <div className="email-panel-heading"><div><span className="email-eyebrow">LOCAL TEST TOOL</span><h3>Simulate inbound email</h3></div></div>
        <p className="email-simulator-intro">Submit a message through the same adapter used by inbound email. Replies are sent to the Mailpit inbox.</p>
        <form ref={formRef} className="email-simulator-form" onSubmit={submit}>
          <label>From<input name="from" type="email" placeholder="customer@example.test" required /></label>
          <label>Subject<input name="subject" placeholder="Question about my account" required /></label>
          <label>Message<textarea name="body" rows="6" placeholder="Write the customer email…" required /></label>
          <label>Attachments<input name="attachments" type="file" multiple onChange={(event) => setAttachmentNames([...event.target.files].map((file) => file.name))} /><small>{attachmentNames.length ? attachmentNames.join(' · ') : 'Metadata is retained; files are not stored or scanned.'}</small></label>
          <button className="btn primary email-submit" type="submit" disabled={channel.busy}>{channel.busy ? 'Processing email…' : 'Send through email channel'}</button>
        </form>
        <div className="email-simulator-foot"><span className="email-live-dot" /> SMTP · localhost:1025 <span>·</span> <a href="http://localhost:8025" target="_blank" rel="noreferrer">Mailpit :8025 ↗</a></div>
      </aside>
    </div>
    {showModal && channel.activeThread && <StepUpModal conversationId={channel.activeThread.conversation_id} requiredAssurance={requiredAssurance} onClose={() => setShowModal(false)} onVerified={(level) => { channel.setAssurance(level); setVerificationNotice(`Email session is now ${level}. Ask the customer to resend the request to continue safely.`); setShowModal(false) }} />}
  </div>
}
