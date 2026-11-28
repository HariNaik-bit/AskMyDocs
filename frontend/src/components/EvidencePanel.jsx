import { ChevronLeft, ChevronRight, FileSearch, Quote, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import { requestBlob } from '../services/api'

export default function EvidencePanel({ citations, preview, selectPreview, documents, protectedPreview = false }) {
  const [failedImage, setFailedImage] = useState('')
  const [loaded, setLoaded] = useState(null)
  const imageUrl = preview ? `/api/documents/${preview.document_id}/pages/${preview.page}` : ''
  const document = documents.find(doc => doc.id === preview?.document_id)

  useEffect(() => {
    if (!imageUrl || !protectedPreview) return
    const controller = new AbortController()
    let objectUrl
    requestBlob(imageUrl, controller.signal).then(blob => {
      if (!controller.signal.aborted) {
        objectUrl = URL.createObjectURL(blob)
        setLoaded({ path: imageUrl, url: objectUrl })
        setFailedImage('')
      }
    }).catch(() => { if (!controller.signal.aborted) setFailedImage(imageUrl) })
    return () => {
      controller.abort()
      if (objectUrl) URL.revokeObjectURL(objectUrl)
      setLoaded(null)
      setFailedImage('')
    }
  }, [imageUrl, protectedPreview])

  const src = protectedPreview ? (loaded?.path === imageUrl ? loaded.url : null) : imageUrl
  const groups = new Map()
  for (const citation of citations) {
    const key = JSON.stringify([citation.document_id, citation.document_name, citation.page])
    if (!groups.has(key)) groups.set(key, [])
    groups.get(key).push(citation)
  }

  return (
    <aside className="panel evidence" aria-label="Sources and PDF preview">
      <div className="panel-title"><FileSearch size={18} /><h2>Evidence</h2></div>
      {preview && (
        <section className="preview" aria-label="PDF preview">
          <div className="preview-head">
            <strong title={preview.document_name}>{preview.document_name}</strong>
            <button type="button" className="icon-button" aria-label="Close preview" onClick={() => selectPreview(null)}><X size={17} /></button>
          </div>
          {failedImage === imageUrl ? <p role="alert" className="muted">Page preview unavailable.</p> :
            src ? <img src={src} alt={`${preview.document_name}, page ${preview.page}`} onError={() => setFailedImage(imageUrl)} /> :
              <p className="muted" role="status">Loading page…</p>}
          <div className="pagination">
            <button type="button" className="icon-button" aria-label="Previous page" disabled={preview.page <= 1} onClick={() => selectPreview({ ...preview, page: preview.page - 1 })}><ChevronLeft size={18} /></button>
            <span>Page {preview.page}{document && ` / ${document.page_count}`}</span>
            <button type="button" className="icon-button" aria-label="Next page" disabled={!document || preview.page >= document.page_count} onClick={() => selectPreview({ ...preview, page: preview.page + 1 })}><ChevronRight size={18} /></button>
          </div>
        </section>
      )}
      {citations.length === 0 && !preview && (
        <div className="evidence-empty"><div className="empty-icon"><Quote size={21} /></div><h3>Sources appear here</h3><p>Open a PDF for a preview, or ask a question to see the excerpts behind the answer.</p></div>
      )}
      <ul className="sources">
        {[...groups.entries()].map(([key, excerpts]) => {
          const source = excerpts[0]
          const available = documents.some(doc => doc.id === source.document_id)
          return (
            <li className="source" key={key}>
              <button type="button" onClick={() => selectPreview(source)} disabled={!available}>
                <span>{source.document_name}</span><span className="page-chip">p. {source.page}</span>
              </button>
              {excerpts.map((item, index) => <blockquote key={index}>{item.excerpt}</blockquote>)}
              {!available && <small>PDF removed from library</small>}
            </li>
          )
        })}
      </ul>
    </aside>
  )
}
