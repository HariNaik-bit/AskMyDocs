export default function AiControls({ options, setOptions, setQuestion, disabled }) {
  function change(key, value) {
    setOptions(previous => ({ ...previous, [key]: value }))
  }
  const defaults = {
    summary: 'Summarize the selected documents.',
    comparison: 'Compare the selected documents.',
    questions: 'Generate study questions from the selected documents.',
    keywords: 'Extract important keywords from the selected documents.',
  }
  return <details className="ai-tools">
    <summary>AI tools <span className="muted">· {options.tool || 'Auto'}</span></summary>
    <div className="actions">
      <label>Tool <select value={options.tool || 'auto'} disabled={disabled} onChange={event => {
        change('tool', event.target.value)
        if (defaults[event.target.value]) setQuestion(current => current.trim() ? current : defaults[event.target.value])
      }}>
        <option value="auto">Automatic</option>
        <option value="search">Ask a question</option>
        <option value="summary">Summarize</option>
        <option value="comparison">Compare documents</option>
        <option value="questions">Generate questions</option>
        <option value="keywords">Extract keywords</option>
      </select></label>
      {options.tool === 'summary' && <>
        <label>Format <select value={options.summary_format || 'short'} onChange={event => change('summary_format', event.target.value)}>
          <option value="short">Short</option><option value="detailed">Detailed</option>
          <option value="bullets">Bullet points</option><option value="sections">Section-wise</option>
          <option value="takeaways">Key takeaways</option>
        </select></label>
        <label>First page <input type="number" min="1" max="300" value={options.page_from ?? ''}
          onChange={event => change('page_from', event.target.value ? Number(event.target.value) : null)} /></label>
        <label>Last page <input type="number" min={options.page_from || 1} max="300" value={options.page_to ?? ''}
          onChange={event => change('page_to', event.target.value ? Number(event.target.value) : null)} /></label>
      </>}
      {options.tool === 'comparison' && <label>Criteria <input maxLength={500} value={options.criteria || ''}
        onChange={event => change('criteria', event.target.value)} placeholder="Optional topic" /></label>}
      {['questions', 'keywords'].includes(options.tool) && <label>Count <input type="number" min="1" max="12"
        value={options.question_count || 5} onChange={event => change('question_count', Number(event.target.value) || 5)} /></label>}
      {options.tool === 'questions' && <>
        <label>Difficulty <select value={options.difficulty || 'beginner'} onChange={event => change('difficulty', event.target.value)}>
          <option>beginner</option><option>intermediate</option><option>advanced</option>
        </select></label>
        <label>Type <select value={options.question_type || 'study'} onChange={event => change('question_type', event.target.value)}>
          <option>study</option><option>short-answer</option><option>descriptive</option><option>interview</option>
        </select></label>
      </>}
    </div>
  </details>
}
