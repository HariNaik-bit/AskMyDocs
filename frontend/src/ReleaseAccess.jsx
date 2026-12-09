import { createContext, useContext, useEffect, useState } from 'react'
import { request } from './services/api'

const Policy = createContext(false)
export const useRelease = () => useContext(Policy)

export function ReleaseNotice() {
  return <aside className="panel" aria-label="Demonstration privacy">
    <h2>Adult developer demonstration in India</h2>
    <p>Use only operator-reviewed, nonsensitive demonstration PDFs. Never enter personal, confidential or sensitive information in documents, questions or chat history.</p>
    <p>Relevant excerpts, questions and recent questions are sent to Gemini. Google may use free-tier inputs and responses to improve its products, and human reviewers may read them. Private storage controls access within AskMyDocs.</p>
    <p>Admission requires an operator review and an invitation. Your age declaration and IP location are limited checks. They cannot prove age or physical location, and a content approval cannot guarantee that every document is safe.</p>
    <a href="https://aistudio.google.com/docs/terms" target="_blank" rel="noreferrer">Read Gemini API terms</a>
  </aside>
}

export function Declarations() {
  return <fieldset>
    <legend>Eligibility and consent</legend>
    <label className="field">Invitation<input name="invitation" type="password" required minLength={43} maxLength={128} autoComplete="off" /></label>
    <label className="field"><input type="checkbox" name="adult" required />I am at least 18 years old.</label>
    <label className="field"><input type="checkbox" name="india" required />I am accessing this developer demonstration from India.</label>
    <label className="field"><input type="checkbox" name="non_sensitive" required />I will use approved nonsensitive PDFs and exclude personal, sensitive and confidential information from questions.</label>
    <label className="field"><input type="checkbox" name="consent" required />I consent to Gemini receiving relevant excerpts and questions, including its disclosed free-tier data handling.</label>
  </fieldset>
}

export function declarationsPayload(form) {
  const data = Object.fromEntries(new FormData(form))
  for (const key of ['adult', 'india', 'non_sensitive', 'consent']) data[key] = data[key] === 'on'
  return data
}

export function ReleaseGate({ children }) {
  const [state, setState] = useState(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let live = true
    fetch('/api/release-policy', { cache: 'no-store' }).then(async response => {
      if (!response.ok) throw new Error()
      const policy = await response.json()
      if (typeof policy.restricted !== 'boolean') throw new Error()
      if (live) setState(policy.restricted)
    }).catch(() => { if (live) setFailed(true) })
    return () => { live = false }
  }, [])
  if (failed) return <main><p role="alert">The access policy could not be verified. Reload to retry.</p></main>
  if (state === null) return <main><p role="status">Checking access policy…</p></main>
  return <Policy.Provider value={state}>{state && <ReleaseNotice />}{children}</Policy.Provider>
}

export function ConsentBoundary({ children, user }) {
  const restricted = useRelease()
  const [accepted, setAccepted] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (!restricted) return
    let live = true
    setAccepted(false)
    request('/api/release/consent').then(result => { if (live) setAccepted(result.accepted === true) })
      .catch(failure => { if (live) setError(failure.message) })
    return () => { live = false }
  }, [restricted, user.id])
  if (!restricted || accepted) return children
  async function submit(event) {
    event.preventDefault()
    if (busy) return
    const body = declarationsPayload(event.currentTarget)
    setBusy(true)
    setError('')
    try {
      const result = await request('/api/release/consent', {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-AskMyDocs-Session': '1' },
        body: JSON.stringify(body),
      })
      setAccepted(result.accepted === true)
    } catch (failure) { setError(failure.message) }
    finally { setBusy(false) }
  }
  return <main className="account-page"><form className="panel account-card" onSubmit={submit}>
    <h1>Demonstration access</h1><Declarations />
    {error && <p role="alert">{error}</p>}
    <button className="button primary" disabled={busy}>Accept and continue</button>
  </form></main>
}
