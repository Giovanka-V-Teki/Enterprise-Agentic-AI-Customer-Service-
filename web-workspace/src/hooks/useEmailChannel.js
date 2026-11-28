import { useCallback, useEffect, useState } from 'react'
import { req } from '../api.js'

export function useEmailChannel() {
  const [threads, setThreads] = useState([])
  const [activeThread, setActiveThread] = useState(null)
  const [assurance, setAssurance] = useState('AL0')
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const refreshThreads = useCallback(async () => {
    const response = await req('/api/v1/channels/email/threads')
    setThreads(response.items || [])
  }, [])

  const openThread = useCallback(async (conversationId) => {
    setBusy(true); setError('')
    try {
      const response = await req(`/api/v1/channels/email/threads/${encodeURIComponent(conversationId)}`)
      setActiveThread(response); setAssurance(response.assurance_level || 'AL0')
    } catch (err) { setError(err.message || 'Thread could not be loaded.') }
    finally { setBusy(false) }
  }, [])

  const sendInbound = useCallback(async (payload) => {
    setBusy(true); setError(''); setResult(null)
    try {
      const response = await req('/api/v1/channels/email/inbound', { method: 'POST', body: payload })
      setResult(response); setAssurance(response.message.assurance_level)
      await refreshThreads()
      await openThread(response.message.conversation_id)
      return response
    } catch (err) { setError(err.message || 'Email could not be processed.'); throw err }
    finally { setBusy(false) }
  }, [openThread, refreshThreads])

  useEffect(() => { refreshThreads().catch((err) => setError(err.message || 'Inbox unavailable.')) }, [refreshThreads])
  return { threads, activeThread, assurance, result, error, busy, refreshThreads, openThread, sendInbound, setError, setAssurance }
}
