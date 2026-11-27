import { useEffect, useState } from 'react'
import { Files } from 'lucide-react'
import { request } from '../services/api'

export default function Workspace() {
  const [status, setStatus] = useState('Connecting to the API…')
  useEffect(() => {
    const controller = new AbortController()
    request('/health', { signal: controller.signal })
      .then(() => setStatus('API connected'))
      .catch(() => { if (!controller.signal.aborted) setStatus('API unavailable') })
    return () => controller.abort()
  }, [])

  return (
    <main className="mx-auto max-w-3xl px-6 py-24">
      <Files size={32} />
      <h1 className="mt-6 text-5xl font-semibold">AskMyDocs</h1>
      <p className="mt-3">Ask questions about your PDFs and follow the evidence.</p>
      <p className="mt-6 text-sm" role="status">{status}</p>
    </main>
  )
}
