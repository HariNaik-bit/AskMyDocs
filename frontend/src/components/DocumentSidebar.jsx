import { FileText, Files, Plus, Search, Trash2, Upload } from 'lucide-react'
import { useRef, useState } from 'react'

const stageLabels = {
  uploading: 'Uploading',
  processing: 'Waiting for server',
  queued: 'Queued for processing',
  extracting: 'Extracting PDF text',
  ocr: 'Reading scanned pages (OCR)',
  embedding: 'Generating embeddings',
  indexing: 'Building search index',
}

export default function DocumentSidebar({ documents, selected, toggle, selectAll, preview, remove, upload, uploadState, showMetadata }) {
  const picker = useRef(null)
  const [filter, setFilter] = useState('')
  const [dragging, setDragging] = useState(false)
  const visible = documents.filter(doc => doc.name.toLowerCase().includes(filter.toLowerCase()))
  const allSelected = documents.length > 0 && selected.length === documents.length

  return (
    <aside className="panel library" aria-label="Document library">
      <div className="panel-title"><Files size={18} /><h2>Library</h2><span className="count">{documents.length}</span></div>
      <div
        className={dragging ? 'dropzone dragging' : 'dropzone'}
        onDragOver={event => { event.preventDefault(); if (!uploadState) setDragging(true) }}
        onDragLeave={() => setDragging(false)}
        onDrop={event => {
          event.preventDefault()
          setDragging(false)
          if (!uploadState) upload(event.dataTransfer.files)
        }}
      >
        <Upload size={20} aria-hidden="true" />
        <button className="button secondary" type="button" disabled={!!uploadState} onClick={() => picker.current.click()}>
          <Plus size={16} /> Add PDFs
        </button>
        <input ref={picker} type="file" accept="application/pdf,.pdf" multiple hidden onChange={event => {
          upload(event.target.files)
          event.target.value = ''
        }} />
        <small>or drag and drop here</small>
      </div>
      {uploadState && (
        <div className="upload-progress" role="status">
          <div>{stageLabels[uploadState.stage] ?? 'Processing'} · {uploadState.current} of {uploadState.total}</div>
          <progress aria-label={uploadState.stage === 'uploading' ? 'Upload progress' : 'PDF processing'} max={100} value={uploadState.stage === 'uploading' ? uploadState.progress : undefined} />
          <small>{uploadState.name}</small>
          {uploadState.stage === 'embedding' && <small>The first PDF may need time to load the embedding model.</small>}
        </div>
      )}
      <label className="filter"><Search size={16} /><input placeholder="Search uploaded documents..." aria-label="Search uploaded documents" value={filter} onChange={event => setFilter(event.target.value)} /></label>
      {documents.length > 0 && <label className="scope"><input type="checkbox" checked={allSelected} onChange={event => selectAll(event.target.checked)} /> Select all documents</label>}
      {visible.length === 0 && <p className="muted sidebar-empty">{documents.length ? 'No PDFs match your search.' : 'Your uploaded PDFs will appear here.'}</p>}
      <ul className="document-list">
        {visible.map(doc => (
          <li key={doc.id} className="document">
            <input type="checkbox" checked={selected.includes(doc.id)} onChange={() => toggle(doc.id)} aria-label={`Include ${doc.name} in questions`} />
            <button type="button" className="document-title" onClick={() => preview(doc)} title={doc.name}>
              <FileText size={16} />
              <span><strong>{doc.name}</strong><small>{doc.page_count} {doc.page_count === 1 ? 'page' : 'pages'} · {Math.max(1, Math.round(doc.size / 1024))} KB</small>
                {showMetadata && doc.uploaded_at && <small className="upload-meta">{new Date(doc.uploaded_at).toLocaleString()} · {doc.status}</small>}
                {!!doc.ocr_pages?.length && <small className="upload-meta">Scanned pages · {doc.ocr_pages
                  .map(item => `p. ${item.page} ${item.status.replaceAll('_', ' ')}`).join(', ')}</small>}</span>
            </button>
            <button className="icon-button delete" type="button" title="Remove PDF" aria-label={`Remove ${doc.name}`} onClick={() => remove(doc)}><Trash2 size={15} /></button>
          </li>
        ))}
      </ul>
    </aside>
  )
}
