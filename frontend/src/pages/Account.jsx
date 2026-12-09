import { Eye, EyeOff, Files, ScanText, FileSearch, Quote } from 'lucide-react'
import { useState } from 'react'
import { Declarations, declarationsPayload, useRelease } from '../ReleaseAccess'
import { authRequest, changePassword, login, logout, request } from '../services/api'

export function Link({ to, navigate, children, ...props }) {
  return <a href={to} {...props} onClick={event => {
    if (event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
      event.preventDefault()
      navigate(to)
    }
  }}>{children}</a>
}

export function Landing({ navigate, user }) {
  return <main className="public-page">
    <section className="landing-intro">
      <span className="hero-icon"><Files size={32} /></span>
      <h1>Find the answer in your PDFs</h1>
      <p>Upload your documents, ask questions in plain language, and open the exact page that supports an answer.</p>
      <div className="actions">
        {user ? <Link to="/dashboard" navigate={navigate} className="button primary">Open dashboard</Link> : <>
          <Link to="/register" navigate={navigate} className="button primary">Create account</Link>
          <Link to="/login" navigate={navigate} className="button secondary">Sign in</Link>
        </>}
      </div>
    </section>
    <section className="landing-steps" aria-label="How it works">
      <article className="panel"><ScanText size={22} /><h2>Upload PDFs</h2><p>AskMyDocs reads each page and indexes the text in your private library.</p></article>
      <article className="panel"><FileSearch size={22} /><h2>Ask or search</h2><p>Search by meaning or ask Gemini to answer using retrieved excerpts.</p></article>
      <article className="panel"><Quote size={22} /><h2>Check the source</h2><p>Read the supporting text and open the cited page in the workspace.</p></article>
    </section>
  </main>
}

function PasswordField({ name, label, autocomplete, minimum }) {
  const [visible, setVisible] = useState(false)
  return <div className="field">
    <label htmlFor={name}>{label}</label>
    <div className="password-field">
      <input id={name} name={name} type={visible ? 'text' : 'password'} required minLength={minimum}
        maxLength={128} autoComplete={autocomplete} />
      <button type="button" className="icon-button" aria-label={`${visible ? 'Hide' : 'Show'} ${label.toLowerCase()}`}
        onClick={() => setVisible(!visible)}>{visible ? <EyeOff size={17} /> : <Eye size={17} />}</button>
    </div>
  </div>
}

export function AuthForm({ register, navigate, protectedRoute }) {
  const restricted = useRelease()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function submit(event) {
    event.preventDefault()
    if (busy) return
    const payload = restricted && register ? declarationsPayload(event.currentTarget) : Object.fromEntries(new FormData(event.currentTarget))
    setBusy(true)
    setError('')
    try {
      if (register) {
        await authRequest('register', payload)
        navigate('/login')
      } else {
        await login(payload)
        navigate('/dashboard')
      }
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }
  return <main className="account-page">
    <form className="panel account-card" onSubmit={submit}>
      <h1>{register ? 'Create an account' : 'Sign in'}</h1>
      {protectedRoute && <p className="muted">Sign in to open your workspace.</p>}
      {register && <label className="field">Full name<input name="full_name" required minLength={2} maxLength={120} autoComplete="name" /></label>}
      <label className="field">Email address<input name="email" type="email" required maxLength={254} autoComplete="email" /></label>
      <PasswordField name="password" label="Password" autocomplete={register ? 'new-password' : 'current-password'} minimum={register ? 12 : 1} />
      {register && <>
        <PasswordField name="confirm_password" label="Confirm password" autocomplete="new-password" minimum={12} />
        <p className="muted field-note">Use at least 12 characters with uppercase and lowercase letters and a digit.</p>
      </>}
      {register && restricted && <Declarations />}
      {error && <p className="inline-error" role="alert">{error}</p>}
      <button type="submit" className="button primary" disabled={busy}>{busy ? 'Please waitÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€šÃ‚Â¦' : register ? 'Create account' : 'Sign in'}</button>
      <Link to={register ? '/login' : '/register'} navigate={navigate}>{register ? 'Already have an account? Sign in' : 'Create an account'}</Link>
    </form>
  </main>
}

export function Settings({ user, setUser, theme, setTheme, navigate }) {
  const [message, setMessage] = useState(null)
  const [busy, setBusy] = useState(false)
  async function save(event, password = false) {
    event.preventDefault()
    const payload = Object.fromEntries(new FormData(event.currentTarget))
    setBusy(true)
    setMessage(null)
    try {
      if (password) {
        await changePassword(payload)
        navigate('/login')
      } else {
        const profile = await request('/api/auth/me', {
          method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
        })
        setUser(profile)
        setMessage({ text: 'Profile saved.' })
      }
    } catch (error) {
      setMessage({ text: error.message, error: true })
    } finally {
      setBusy(false)
    }
  }

  return <main className="settings-page">
    <h1>Settings</h1>
    {message && <p className={message.error ? 'inline-error' : ''} role={message.error ? 'alert' : 'status'}>{message.text}</p>}
    <form className="panel account-card" onSubmit={save}>
      <h2>Profile</h2>
      <label className="field">Full name<input name="full_name" defaultValue={user.full_name} required minLength={2} maxLength={120} /></label>
      <p className="muted">{user.email}</p>
      <p className="muted">Joined {new Date(user.created_at).toLocaleDateString()}</p>
      <button type="submit" className="button primary" disabled={busy}>Save profile</button>
    </form>
    <form className="panel account-card" onSubmit={event => save(event, true)}>
      <h2>Change password</h2>
      <PasswordField name="current_password" label="Current password" autocomplete="current-password" />
      <PasswordField name="password" label="New password" autocomplete="new-password" minimum={12} />
      <PasswordField name="confirm_password" label="Confirm new password" autocomplete="new-password" minimum={12} />
      <button type="submit" className="button secondary" disabled={busy}>Update password</button>
    </form>
    <section className="panel account-card">
      <h2>Appearance</h2>
      <label className="field">Theme<select value={theme} onChange={event => setTheme(event.target.value)}><option value="light">Light</option><option value="dark">Dark</option></select></label>
      <button className="button secondary" type="button" onClick={async () => {
        try { await logout(); navigate('/login') }
        catch (error) { setMessage({ text: error.message, error: true }) }
      }}>Sign out</button>
    </section>
  </main>
}
