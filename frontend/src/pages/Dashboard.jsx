import { useEffect, useState } from 'react'
import { Database, Files, MessageSquare, MessageSquarePlus, Upload } from 'lucide-react'
import { request } from '../services/api'
import { Link } from './Account'

export default function Dashboard({ navigate }) {
  const [dashboard, setDashboard] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    request('/api/dashboard', { signal: controller.signal })
      .then(setDashboard)
      .catch(failure => { if (!controller.signal.aborted) setError(failure.message) })
    return () => controller.abort()
  }, [])
  return <main className="dashboard-page">
    <div className="dashboard-heading">
      <h1>Dashboard</h1>
      <div className="actions">
        <Link to="/documents" navigate={navigate} className="button secondary"><Upload size={17} /> Upload PDFs</Link>
        <Link to="/chat" navigate={navigate} className="button primary"><MessageSquarePlus size={17} /> Start new chat</Link>
      </div>
    </div>
    {error && <p className="inline-error" role="alert">{error}</p>}
    {!dashboard && !error && <div className="loading" role="status">Loading dashboard…<div /><div /></div>}
    {dashboard && <>
      <div className="dashboard-stats">
        {[
          [Files, 'Uploaded documents', dashboard.document_count],
          [MessageSquare, 'Conversations', dashboard.conversation_count],
          [MessageSquarePlus, 'Questions asked', dashboard.question_count],
          [Database, 'Indexed chunks', dashboard.chunk_count],
        ].map(([Icon, label, count]) => <article key={label} className="panel stat"><Icon size={19} /><strong>{count}</strong><span>{label}</span></article>)}
      </div>
      <div className="dashboard-recent">
        <section className="panel">
          <h2>Recent documents</h2>
          {dashboard.recent_documents.length ? <ul>{dashboard.recent_documents.map(doc =>
            <li key={doc.id}><Link to={`/documents/${doc.id}`} navigate={navigate}>{doc.name}</Link><small>{doc.page_count} pages</small></li>,
          )}</ul> : <p className="muted">Your uploaded PDFs will appear here.</p>}
        </section>
        <section className="panel">
          <h2>Recent conversations</h2>
          {dashboard.recent_conversations.length ? <ul>{dashboard.recent_conversations.map(chat =>
            <li key={chat.id}><Link to={`/chat/${chat.id}`} navigate={navigate}>{chat.title}</Link><small>{new Date(chat.updated_at).toLocaleDateString()}</small></li>,
          )}</ul> : <p className="muted">Start a chat to save a conversation.</p>}
        </section>
      </div>
    </>}
  </main>
}
