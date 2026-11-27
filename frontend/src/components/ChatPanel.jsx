import { ArrowUp, BookOpen, Copy, FileSearch, ListChecks, RotateCw, Sparkles, Trash2 } from 'lucide-react'
import Markdown from 'react-markdown'

const suggestions = [
  { icon: ListChecks, label: 'Find the key takeaways', question: 'What are the key takeaways from the selected documents?' },
  { icon: FileSearch, label: 'Find dates and deadlines', question: 'What dates or deadlines are stated in the selected documents?' },
  { icon: BookOpen, label: 'Explain the main idea', question: 'What is the main idea of the selected documents?' },
]

export default function ChatPanel({ turns, question, setQuestion, ask, regenerate, clear, busy, selectedCount, showSources, notify }) {
  async function copyAnswer(value) {
    try {
      await navigator.clipboard.writeText(value)
      notify('Answer copied.')
    } catch {
      notify('Clipboard unavailable. You can select and copy the answer.', true)
    }
  }

  return (
    <section className="panel chat" aria-label="Document chat">
      <div className="panel-title">
        <Sparkles size={18} /><h2>Document chat</h2>
        <button className="icon-button clear-chat" type="button" aria-label="Clear chat" title="Clear chat" disabled={busy || turns.length === 0} onClick={clear}><Trash2 size={17} /></button>
      </div>
      <div className="chat-body" aria-live="polite">
        {turns.length === 0 && !busy && (
          <div className="welcome">
            <div className="hero-icon"><Sparkles size={28} /></div>
            <h1>What would you like to<br className="desktop-break" /> find in your PDFs?</h1>
            <p>Ask a question and follow the answer back to the page it came from.</p>
            <div className="suggestions">
              {suggestions.map(({ icon: Icon, label, question: suggestion }) => (
                <button type="button" key={label} onClick={() => setQuestion(suggestion)}><Icon size={17} />{label}</button>
              ))}
            </div>
          </div>
        )}
        {turns.map((turn, index) => (
          <article className="turn" key={index}>
            <div className="question-bubble">{turn.question}</div>
            <div className="answer">
              <div className="answer-label"><Sparkles size={16} /> AskMyDocs</div>
              <div className="markdown"><Markdown skipHtml disallowedElements={['img', 'a']} unwrapDisallowed>{turn.answer}</Markdown></div>
              <div className="answer-actions">
                <button type="button" className="button text-button" onClick={() => showSources(turn.citations)}><FileSearch size={15} /> {turn.citations.length} {turn.citations.length === 1 ? 'source' : 'sources'}</button>
                <button type="button" className="icon-button" aria-label="Copy answer" title="Copy answer" onClick={() => copyAnswer(turn.answer)}><Copy size={16} /></button>
                {index === turns.length - 1 && <button type="button" className="icon-button" aria-label="Regenerate answer" title="Regenerate answer" disabled={busy} onClick={regenerate}><RotateCw size={16} /></button>}
              </div>
            </div>
          </article>
        ))}
        {busy && <div className="loading" role="status"><span>Searching documents and drafting an answer…</span><div /><div /></div>}
      </div>
      <form className="composer" onSubmit={event => { event.preventDefault(); ask() }}>
        <div className="composer-input">
          <textarea aria-label="Ask about your PDFs" placeholder="Ask a question about your PDFs..." value={question} onChange={event => setQuestion(event.target.value)} rows={2} maxLength={2000} />
          <button type="submit" className="button primary send" aria-label="Send question" disabled={busy || !question.trim() || selectedCount === 0}><ArrowUp size={21} /></button>
        </div>
        <div className="composer-meta"><span>{selectedCount} {selectedCount === 1 ? 'PDF' : 'PDFs'} selected</span><span>Questions and relevant PDF excerpts may be sent to Google Gemini.</span></div>
      </form>
    </section>
  )
}
