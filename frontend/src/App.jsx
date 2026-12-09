import { Files, LogOut, Moon, Sun, UserRound } from 'lucide-react'
import { useEffect, useState } from 'react'
import { logout, observeSession, refreshSession } from './services/api'
import { AuthForm, Landing, Link, Settings } from './pages/Account'
import Dashboard from './pages/Dashboard'
import Workspace from './pages/Workspace'
import { ConsentBoundary } from './ReleaseAccess'
import './workspace.css'
import './account.css'

export default function App() {
  const [path, setPath] = useState(window.location.pathname)
  const [theme, setTheme] = useState(() => localStorage.getItem('askmydocs-theme') ?? 'light')
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(true)
  const [menuError, setMenuError] = useState('')

  useEffect(() => {
    let mounted = true
    const unsubscribe = observeSession(setUser)
    const updatePath = () => setPath(window.location.pathname)
    window.addEventListener('popstate', updatePath)
    refreshSession().catch(() => {}).finally(() => { if (mounted) setLoading(false) })
    return () => { mounted = false; unsubscribe(); window.removeEventListener('popstate', updatePath) }
  }, [])

  useEffect(() => { localStorage.setItem('askmydocs-theme', theme) }, [theme])

  function navigate(to) {
    window.history.pushState({}, '', to)
    setPath(to)
    setMenuError('')
  }

  const publicRoute = ['/', '/login', '/register'].includes(path)
  let content
  if (path === '/') content = <Landing navigate={navigate} user={user} />
  else if (loading) content = <main className="account-page"><div className="loading" role="status">Checking your sessionÃ¢â‚¬Â¦<div /><div /></div></main>
  else if (!user || publicRoute) content = <AuthForm key={path} register={path === '/register'} navigate={navigate} protectedRoute={!publicRoute} />
  else if (path === '/dashboard') content = <Dashboard navigate={navigate} />
  else if (path === '/settings') content = <Settings user={user} setUser={setUser} theme={theme} setTheme={setTheme} navigate={navigate} />
  else if (path === '/documents' || path.startsWith('/documents/')) {
    content = <Workspace key="documents" persistent view="documents" path={path} navigate={navigate} />
  } else content = <Workspace key={user.id} persistent path={path} navigate={navigate} />

  return <div className="app" data-theme={theme}>
    <header className="topbar">
      <div className="topbar-inner authenticated-bar">
        <Link to={user ? '/dashboard' : '/'} navigate={navigate} className="brand"><span className="brand-mark"><Files size={20} /></span>AskMyDocs</Link>
        {user && <nav aria-label="Workspace navigation">
          {['Dashboard', 'Documents', 'Chat', 'Settings'].map(label => {
            const to = `/${label.toLowerCase()}`
            return <Link key={label} to={to} navigate={navigate}
              aria-current={path === to || path.startsWith(`${to}/`) ? 'page' : undefined}>{label}</Link>
          })}
        </nav>}
        <div className="actions">
          <button className="icon-button" type="button" aria-label={`Use ${theme === 'light' ? 'dark' : 'light'} mode`}
            onClick={() => setTheme(theme === 'light' ? 'dark' : 'light')}>{theme === 'light' ? <Moon size={18} /> : <Sun size={18} />}</button>
          {user && <details className="profile-menu">
            <summary><UserRound size={17} /><span>{user.full_name}</span></summary>
            <div className="panel profile-options">
              <Link to="/settings" navigate={navigate}>Profile settings</Link>
              <button className="button secondary" type="button" onClick={async () => {
                try { await logout(); navigate('/login') }
                catch (error) { setMenuError(error.message) }
              }}><LogOut size={15} /> Sign out</button>
            </div>
          </details>}
        </div>
      </div>
    </header>
    {menuError && <p className="inline-error" role="alert">{menuError}</p>}
    {user && !publicRoute ? <ConsentBoundary user={user}>{content}</ConsentBoundary> : content}
  </div>
}
