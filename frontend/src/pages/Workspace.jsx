import { useEffect, useRef, useState } from 'react'
import { CircleCheck, Files, Moon, Sun, X } from 'lucide-react'
import ChatPanel from '../components/ChatPanel'
import DocumentSidebar from '../components/DocumentSidebar'
import EvidencePanel from '../components/EvidencePanel'
import ConversationList from '../components/ConversationList'
import ContentSearch from '../components/ContentSearch'
import { request, requestBlob, requestChatStream, uploadPdf } from '../services/api'
import '../workspace.css'

export default function Workspace({ persistent = false, view = 'chat', path = '/chat', navigate }) {
  const [documents, setDocuments] = useState([])
  const [selected, setSelected] = useState([])
  const [uploadState, setUploadState] = useState(null)
  const [turns, setTurns] = useState([])
  const [toolOptions, setToolOptions] = useState({})
  const [progress, setProgress] = useState('')
  const generation = useRef(null)
  const retry = useRef(null)
  const [question, setQuestion] = useState('')
  const [busy, setBusy] = useState(false)
  const uploading = useRef(false)
  const asking = useRef(false)
  const selectionRestored = useRef(false)
  const [citations, setCitations] = useState([])
  const [preview, setPreview] = useState(null)
  const [toast, setToast] = useState(null)
  const [status, setStatus] = useState('Connecting…')
  const [theme, setTheme] = useState(() => localStorage.getItem('askmydocs-theme') ?? 'light')
  const [conversations, setConversations] = useState([])
  const [loadingHistory, setLoadingHistory] = useState(false)
  const conversationId = persistent && view === 'chat' ? path.split('/')[2] : null
  const documentId = persistent && view === 'documents' ? path.split('/')[2] : null
  const availableSelection = selected.filter(id => documents.some(doc => doc.id === id))

  useEffect(() => {
    const controller = new AbortController()
    const options = { signal: controller.signal }
    Promise.all([request('/health', options), request('/api/documents', options)])
      .then(([, docs]) => {
        if (controller.signal.aborted) return
        setDocuments(docs)
        if (!selectionRestored.current) setSelected(docs.map(doc => doc.id))
        setStatus('API connected')
      })
      .catch(() => { if (!controller.signal.aborted) setStatus('API unavailable') })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (!persistent || view !== 'chat') return
    const controller = new AbortController()
    request('/api/conversations', { signal: controller.signal }).then(setConversations)
      .catch(error => { if (!controller.signal.aborted) notify(error.message, true) })
    return () => controller.abort()
  }, [persistent, view])

  useEffect(() => {
    if (!persistent || view !== 'chat') return
    setTurns([])
    setQuestion('')
    setCitations([])
    setPreview(null)
    if (!conversationId) { setLoadingHistory(false); return }
    const controller = new AbortController()
    setLoadingHistory(true)
    request(`/api/conversations/${conversationId}/messages`, { signal: controller.signal })
      .then(messages => {
        if (controller.signal.aborted) return
        const restored = []
        messages.forEach((message, index) => {
          const question = messages[index - 1]
          if (message.role === 'assistant' && question?.role === 'user') {
            const assessment = message.assessment || {}
            const bullets = message.content.split('\n').filter(line => line.startsWith('- ')).map(line => line.slice(2))
            restored.push({ question: question.content, answer: message.content, ...assessment,
              options: assessment.controls,
              suggestions: assessment.tool === 'questions' ? bullets : [],
              keywords: assessment.tool === 'keywords' ? bullets : [],
              documentIds: question.document_ids, citations: message.citations })
          }
        })
        setTurns(restored)
        setCitations(restored.at(-1)?.citations ?? [])
        if (restored.length) {
          selectionRestored.current = true
          setSelected(restored.at(-1).documentIds)
        }
      })
      .catch(error => { if (!controller.signal.aborted) notify(error.message, true) })
      .finally(() => { if (!controller.signal.aborted) setLoadingHistory(false) })
    return () => controller.abort()
  }, [persistent, view, conversationId])

  useEffect(() => {
    if (!documentId) return
    const doc = documents.find(item => item.id === documentId)
    if (doc) setPreview({ document_id: doc.id, document_name: doc.name, page: 1 })
  }, [documentId, documents])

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

  async function reloadConversations() {
    setConversations(await request('/api/conversations'))
  }

  async function conversationAction(action) {
    try {
      await action()
      await reloadConversations()
    } catch (error) {
      notify(error.message, true)
    }
  }

  async function ask(regenerate = false) {
    if (asking.current || loadingHistory) return
    const prior = regenerate ? turns.slice(0, -1) : turns
    const userQuestion = regenerate ? turns.at(-1)?.question : question.trim()
    const documentIds = (regenerate ? turns.at(-1)?.documentIds : selected)
      ?.filter(id => documents.some(doc => doc.id === id))
    if (!userQuestion || !documentIds?.length) return
    asking.current = true
    setBusy(true)
    setProgress('')
    const controller = new AbortController()
    generation.current = controller
    try {
      const body = {
        question: userQuestion, document_ids: documentIds,
        ...(persistent ? { ...(regenerate ? (turns.at(-1)?.options || {}) : toolOptions),
          conversation_id: conversationId || null, regenerate } :
          { previous_questions: prior.slice(-3).map(turn => turn.question) }),
      }
      const key = JSON.stringify(body)
      if (retry.current?.key !== key) retry.current = { key, id: crypto.randomUUID() }
      const result = persistent ? await requestChatStream({ ...body, request_id: retry.current.id },
        controller.signal, setProgress) : await request('/api/chat/ask', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: key,
      })
      retry.current = null
      setTurns([...prior, { ...result, question: userQuestion, documentIds, options: toolOptions }])
      if (!regenerate) setQuestion(current => current.trim() === userQuestion ? '' : current)
      showSources(result.citations)
      if (persistent) {
        if (result.conversation_id !== conversationId) navigate(`/chat/${result.conversation_id}`)
        await reloadConversations().catch(error => notify(error.message, true))
      }
    } catch (error) {
      if (!controller.signal.aborted) notify(error.message, true)
    } finally {
      asking.current = false
      generation.current = null
      setBusy(false)
    }
  }

  useEffect(() => () => generation.current?.abort(), [])

  async function exportConversation(format) {
    try {
      const blob = await requestBlob(`/api/conversations/${conversationId}/export?format=${format}`)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `conversation.${format}`
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (error) {
      notify(error.message, true)
    }
  }

  async function searchKeyword(query) {
    try {
      const results = await request('/api/documents/search', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query, document_ids: availableSelection }),
      })
      showSources(results)
    } catch (error) {
      notify(error.message, true)
    }
  }

  async function clear() {
    if (persistent && conversationId) {
      if (!window.confirm('Clear all messages from this conversation?')) return
      try {
        await request(`/api/conversations/${conversationId}/messages`, { method: 'DELETE' })
      } catch (error) {
        notify(error.message, true)
        return
      }
    }
    setTurns([])
    setQuestion('')
    showSources([])
  }

  return (
    <div className={persistent ? undefined : 'app'} data-theme={persistent ? undefined : theme}>
      {!persistent && <header className="topbar">
        <div className="topbar-inner">
          <div className="brand"><span className="brand-mark"><Files size={20} /></span> AskMyDocs</div>
          <div className="flex items-center gap-3">
            <span className="status" role="status">{status === 'API connected' && <CircleCheck size={15} />}{status}</span>
            <button type="button" className="icon-button" aria-label={`Use ${theme === 'light' ? 'dark' : 'light'} mode`} onClick={() => setTheme(theme === 'light' ? 'dark' : 'light')}>
              {theme === 'light' ? <Moon size={18} /> : <Sun size={18} />}
            </button>
          </div>
        </div>
      </header>}
      <main className="workspace">
        <div className="workspace-library">
          <DocumentSidebar documents={documents} selected={availableSelection} upload={upload} uploadState={uploadState} remove={remove}
          showMetadata={view === 'documents'}
          preview={doc => setPreview({ document_id: doc.id, document_name: doc.name, page: 1 })}
          toggle={id => setSelected(ids => ids.includes(id) ? ids.filter(item => item !== id) : [...ids, id])}
          selectAll={checked => setSelected(checked ? documents.map(doc => doc.id) : [])} />
          {persistent && view === 'chat' && <ConversationList conversations={conversations} selected={conversationId}
            disabled={busy || loadingHistory} open={id => navigate(`/chat/${id}`)}
            create={() => conversationAction(async () => {
              const created = await request('/api/conversations', { method: 'POST' })
              navigate(`/chat/${created.id}`)
            })}
            rename={(id, title) => conversationAction(() => request(`/api/conversations/${id}`, {
              method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title }),
            }))}
            remove={id => {
              if (window.confirm('Delete this conversation and its messages?')) conversationAction(async () => {
                await request(`/api/conversations/${id}`, { method: 'DELETE' })
                if (id === conversationId) navigate('/chat')
              })
            }} />}
        </div>
        {view === 'documents' ? <ContentSearch selected={availableSelection} showSources={showSources} /> :
          <ChatPanel turns={turns} question={question} setQuestion={setQuestion} busy={busy || loadingHistory}
            selectedCount={availableSelection.length}
            options={persistent ? toolOptions : undefined} setOptions={setToolOptions} progress={progress}
            cancel={persistent && busy ? () => generation.current?.abort() : undefined}
            exportConversation={conversationId ? exportConversation : undefined} searchKeyword={searchKeyword}
            ask={() => ask()} regenerate={() => ask(true)} clear={clear} showSources={showSources} notify={notify} />}
        <EvidencePanel citations={citations} preview={preview} selectPreview={setPreview} documents={documents}
          protectedPreview={persistent} />
      </main>
      {toast && <div className={`toast ${toast.error ? 'error' : ''}`} role={toast.error ? 'alert' : 'status'}>
        <span>{toast.message}</span><button type="button" className="icon-button" aria-label="Dismiss notification" onClick={() => setToast(null)}><X size={16} /></button>
      </div>}
    </div>
  )
}
