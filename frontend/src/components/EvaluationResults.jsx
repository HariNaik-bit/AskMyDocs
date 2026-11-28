import { useState } from 'react'
import snapshots from '../evaluation-summary.json'

const percent = value => value == null ? 'Not evaluated' : `${(100 * value).toFixed(1)}%`
const ms = value => value == null ? 'Not evaluated' : `${Math.round(value).toLocaleString()} ms`
const modes = { live: 'Live Gemini', mocked: 'Mocked provider', local: 'Deterministic local checks' }
const runLabel = report => {
  if (report.revision === 'phase51-fresh') return 'Fresh holdout'
  if (report.revision === 'phase51-regression') return 'Phase 5.1 regression'
  return report.revision
}

export default function EvaluationResults() {
  const [selected, setSelected] = useState(snapshots.length - 1)
  const report = snapshots[selected]
  if (!report) return null
  const baseline = snapshots.slice(0, selected).findLast(item =>
    item.mode === report.mode && item.dataset === report.dataset)
  const metrics = report.summary
  return <section className="panel stat" aria-labelledby="evaluation-heading">
    <h2 id="evaluation-heading">Synthetic evaluation</h2>
    <label>Evaluation run <select value={selected} onChange={event => setSelected(Number(event.target.value))}>
      {snapshots.map((item, index) => <option key={`${item.mode}-${item.revision}`} value={index}>
        {modes[item.mode]} · {runLabel(item)}
      </option>)}
    </select></label>
    <p>{report.date.slice(0, 10)} · {report.dataset} · {report.model}</p>
    <p>{metrics.n} of {metrics.selected} questions evaluated ({percent(metrics.completion)})</p>
    {metrics.completion < 1 && <p>Incomplete run · strict success across selected cases {percent(metrics.strict_all_selected)}</p>}
    <p>Strict fact matching {percent(metrics.strict_accuracy)} · Partial credit {percent(metrics.partial_credit)}</p>
    <p>Citation correctness {percent(metrics.citation_correctness)} · Citation completeness {percent(metrics.citation_completeness)}</p>
    <p>Correct abstention {percent(metrics.abstention_accuracy)} · Unsupported claim rate {percent(metrics.unsupported_claim_rate)}</p>
    <p>Mean response {ms(metrics.latency?.mean)} · P95 {ms(metrics.latency?.p95)}</p>
    {baseline && baseline !== report && <p>
      Baseline mean {ms(baseline.summary.latency?.mean)} · P95 {ms(baseline.summary.latency?.p95)} · {baseline.summary.n} evaluated
    </p>}
    <details>
      <summary>Retrieval metrics at 5</summary>
      <ul>{['semantic', 'lexical', 'hybrid'].map(strategy => {
        const result = metrics.retrieval[`${strategy}@5`]
        return <li key={strategy}>{strategy}: recall {percent(result?.recall)} · precision {percent(result?.precision)} · MRR {result?.rr?.toFixed(3) ?? 'Not evaluated'}</li>
      })}</ul>
    </details>
    <details>
      <summary>Accuracy by category and answer support</summary>
      <ul>{Object.entries(metrics.per_category).map(([category, entry]) =>
        <li key={category}>{category}: {percent(entry.strict_accuracy)} ({entry.n})</li>,
      )}</ul>
      <ul>{Object.entries(metrics.support).map(([label, count]) => <li key={label}>{label}: {count}</li>)}</ul>
    </details>
    <p className="muted">Automated checks on synthetic documents. Human-reviewed score: Not evaluated.</p>
  </section>
}
