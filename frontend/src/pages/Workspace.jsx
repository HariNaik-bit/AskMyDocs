import { useEffect, useRef, useState } from 'react'
import { CircleCheck, Files, Moon, Sun, X } from 'lucide-react'
import ChatPanel from '../components/ChatPanel'
import DocumentSidebar from '../components/DocumentSidebar'
import EvidencePanel from '../components/EvidencePanel'
import { request, uploadPdf } from '../services/api'
import '../workspace.css'

export default function Workspace() {
  const [documents, setDocuments] = useState([])
  const [selected, setSelected] = useState([])
  const [uploadState, setUploadState] = useState(null)
  const [turns, setTurns] = useState([])
  const [question, setQuestion] = useState('')
  const [busy, setBusy] = useState(false)
  const uploading = useRef(false)
  const asking = useRef(false)
  const [citations, setCitations] = useState([])
  const [preview, setPreview] = useState(null)
  const [toast, setToast] = useState(null)
  const [status, setStatus] = useState('Connecting…')
  const [theme, setTheme] = useState(() => localStorage.getItem('askmydocs-theme') ?? 'light')

  useEffect(() => {
    const controller = new AbortController()
    const options = { signal: controller.signal }
    Promise.all([request('/health', options), request('/api/documents', options)])
      .then(([, docs]) => {
        if (controller.signal.aborted) return
        setDocuments(docs)
        setSelected(docs.map(doc => doc.id))
        setStatus('API connected')
      })
      .catch(() => { if (!controller.signal.aborted) setStatus('API unavailable') })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    localStorage.setItem('askmydocs-theme', theme)
  }, [theme])

  useEffect(() => {
    if (!toast || toast.error) return
    const timeout = setTimeout(() => setToast(null), 4500)
    return () => clearTimeout(timeout)
  }, [toast])

  function notify(message, error = false) {
    setToast({ message, error })
  }

  async function upload(files) {
    const queue = Array.from(files)
    if (!queue.length || uploading.current) return
    uploading.current = true
    const failures = []
    let added = 0
    for (const [index, file] of queue.entries()) {
      const progress = { name: file.name, current: index + 1, total: queue.length, stage: 'uploading' }
      setUploadState(progress)
      try {
        if (!file.name.toLowerCase().endsWith('.pdf')) throw new Error('Choose a PDF file.')
        const doc = await uploadPdf(file, status => setUploadState({ ...progress, ...status }))
        setDocuments(items => [...items, doc])
        setSelected(ids => [...ids, doc.id])
        added++
      } catch (error) {
        failures.push(`${file.name} — ${error.message}`)
      }
    }
    uploading.current = false
    setUploadState(null)
    const success = added ? `${added} ${added === 1 ? 'PDF' : 'PDFs'} indexed. ` : ''
    notify(success + failures.join(' '), failures.length > 0)
  }

  async function remove(doc) {
    if (!window.confirm(`Remove ${doc.name} from this workspace?`)) return
    try {
      await request(`/api/documents/${doc.id}`, { method: 'DELETE' })
      setDocuments(items => items.filter(item => item.id !== doc.id))
      setSelected(ids => ids.filter(id => id !== doc.id))
      setPreview(current => current?.document_id === doc.id ? null : current)
      notify('PDF removed.')
    } catch (error) {
      notify(error.message, true)
    }
  }

  function showSources(sources) {
    setCitations(sources)
    setPreview(sources.find(source => documents.some(doc => doc.id === source.document_id)) ?? null)
  }

  async function ask(regenerate = false) {
    if (asking.current) return
    const prior = regenerate ? turns.slice(0, -1) : turns
    const userQuestion = regenerate ? turns.at(-1)?.question : question.trim()
    const documentIds = regenerate ? turns.at(-1)?.documentIds : selected
    if (!userQuestion || !documentIds?.length) return
    asking.current = true
    setBusy(true)
    try {
      const result = await request('/api/chat/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          question: userQuestion,
          document_ids: documentIds,
          previous_questions: prior.slice(-3).map(turn => turn.question),
        }),
      })
      setTurns([...prior, { ...result, question: userQuestion, documentIds }])
      if (!regenerate) setQuestion(current => current.trim() === userQuestion ? '' : current)
      showSources(result.citations)
    } catch (error) {
      notify(error.message, true)
    } finally {
      asking.current = false
      setBusy(false)
    }
  }

  function clear() {
    setTurns([])
    setQuestion('')
    showSources([])
  }

  return (
    <div className="app" data-theme={theme}>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand"><span className="brand-mark"><Files size={20} /></span> AskMyDocs</div>
          <div className="flex items-center gap-3">
            <span className="status" role="status">{status === 'API connected' && <CircleCheck size={15} />}{status}</span>
            <button type="button" className="icon-button" aria-label={`Use ${theme === 'light' ? 'dark' : 'light'} mode`} onClick={() => setTheme(theme === 'light' ? 'dark' : 'light')}>
              {theme === 'light' ? <Moon size={18} /> : <Sun size={18} />}
            </button>
          </div>
        </div>
      </header>
      <main className="workspace">
        <DocumentSidebar documents={documents} selected={selected} upload={upload} uploadState={uploadState} remove={remove}
          preview={doc => setPreview({ document_id: doc.id, document_name: doc.name, page: 1 })}
          toggle={id => setSelected(ids => ids.includes(id) ? ids.filter(item => item !== id) : [...ids, id])}
          selectAll={checked => setSelected(checked ? documents.map(doc => doc.id) : [])} />
        <ChatPanel turns={turns} question={question} setQuestion={setQuestion} busy={busy} selectedCount={selected.length}
          ask={() => ask()} regenerate={() => ask(true)} clear={clear} showSources={showSources} notify={notify} />
        <EvidencePanel citations={citations} preview={preview} selectPreview={setPreview} documents={documents} />
      </main>
      {toast && <div className={`toast ${toast.error ? 'error' : ''}`} role={toast.error ? 'alert' : 'status'}>
        <span>{toast.message}</span><button type="button" className="icon-button" aria-label="Dismiss notification" onClick={() => setToast(null)}><X size={16} /></button>
      </div>}
    </div>
  )
}
