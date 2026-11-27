import { afterEach, expect, test, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import App from '../src/App'
import { request } from '../src/services/api'

const user = { id: 'u1', full_name: 'Sample Reader', email: 'reader@example.com', created_at: '2026-01-01' }
const token = { access_token: 'test-token', user }
const stats = { document_count: 1, conversation_count: 2, question_count: 3, chunk_count: 10,
  recent_documents: [], recent_conversations: [] }
const doc = { id: 'd1', name: 'sample.pdf', page_count: 2, size: 500, uploaded_at: '2026-01-01', status: 'ready' }

function reply(data, status = 200) {
  return { ok: status < 400, status, json: async () => data }
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
  window.history.replaceState({}, '', '/')
})

function open(path, routes) {
  window.history.replaceState({}, '', path)
  const call = vi.fn(async (url, options) => routes(url, options) ?? reply({ detail: 'Unexpected request' }, 500))
  vi.stubGlobal('fetch', call)
  render(<App />)
  return call
}

test('protects a private route, signs in, shows real dashboard statistics and signs out', async () => {
  const fetcher = open('/dashboard', url => {
    if (url.endsWith('/refresh')) return reply({ detail: 'Session expired' }, 401)
    if (url.endsWith('/login')) return reply(token)
    if (url.endsWith('/dashboard')) return reply(stats)
    if (url.endsWith('/logout')) return reply(null, 204)
  })
  const submit = await screen.findByRole('button', { name: 'Sign in', exact: true })
  fireEvent.change(screen.getByLabelText('Email address'), { target: { value: user.email } })
  fireEvent.change(screen.getByLabelText('Password', { exact: true }), { target: { value: 'Password12345' } })
  fireEvent.click(screen.getByRole('button', { name: 'Show password' }))
  expect(screen.getByLabelText('Password', { exact: true }).type).toBe('text')
  fireEvent.click(submit)
  expect(await screen.findByText('Indexed chunks')).toBeTruthy()
  expect(screen.getByText('10')).toBeTruthy()
  const dashboardCall = fetcher.mock.calls.find(([url]) => url === '/api/dashboard')
  expect(dashboardCall[1].headers.get('Authorization')).toBe('Bearer test-token')
  fireEvent.click(screen.getByText(user.full_name))
  fireEvent.click(screen.getByRole('button', { name: 'Sign out' }))
  expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeTruthy()
})

test('submits the registration form and sends the user to sign in', async () => {
  const fetcher = open('/register', url => {
    if (url.endsWith('/refresh')) return reply({ detail: 'Session expired' }, 401)
    if (url.endsWith('/register')) return reply(user, 201)
  })
  await screen.findByRole('heading', { name: 'Create an account' })
  for (const [label, value] of [['Full name', 'Sample Reader'], ['Email address', user.email],
    ['Password', 'Password12345'], ['Confirm password', 'Password12345']]) {
    fireEvent.change(screen.getByLabelText(label, { exact: true }), { target: { value } })
  }
  fireEvent.click(screen.getByRole('button', { name: 'Create account' }))
  await screen.findByRole('heading', { name: 'Sign in' })
  const registration = fetcher.mock.calls.find(([url]) => url.endsWith('/register'))
  expect(JSON.parse(registration[1].body).confirm_password).toBe('Password12345')
})

test('restores a saved conversation and searches document text by meaning', async () => {
  const fetcher = open('/chat/c1', url => {
    if (url.endsWith('/refresh')) return reply(token)
    if (url === '/health') return reply({ status: 'ok' })
    if (url === '/api/documents') return reply([doc])
    if (url === '/api/conversations') return reply([{ id: 'c1', title: 'Observatory hours' }])
    if (url === '/api/conversations/c1/messages') return reply([
      { role: 'user', content: 'When does it open?', document_ids: [doc.id] },
      { role: 'assistant', content: 'The observatory opens at 9 a.m.', citations: [] },
    ])
    if (url === '/api/documents/search') return reply([
      { document_id: doc.id, document_name: doc.name, page: 2, excerpt: 'Found a matching passage.' },
    ])
    if (url.includes('/pages/')) return { ok: true, blob: async () => new Blob([]) }
  })
  expect(await screen.findByText('The observatory opens at 9 a.m.')).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Observatory hours', exact: true })).toBeTruthy()
  fireEvent.click(within(screen.getByRole('navigation')).getByText('Documents'))
  expect(await screen.findByText(/ready/)).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Search by meaning'), { target: { value: 'Opening hours' } })
  fireEvent.click(screen.getByRole('checkbox', { name: 'Search selected PDFs only' }))
  fireEvent.click(screen.getByRole('button', { name: 'Search', exact: true }))
  expect(await screen.findByText('Found a matching passage.')).toBeTruthy()
  const search = fetcher.mock.calls.find(([url]) => url === '/api/documents/search')
  expect(JSON.parse(search[1].body).document_ids).toEqual([doc.id])
})

test('a rejected access token refreshes once and returns to sign in if the cookie has expired', async () => {
  let refreshes = 0
  open('/dashboard', url => {
    if (url.endsWith('/refresh')) {
      refreshes++
      return refreshes < 3 ? reply({ ...token, access_token: `token-${refreshes}` }) : reply({ detail: 'Session expired' }, 401)
    }
    if (url.endsWith('/dashboard')) return refreshes === 1 ? reply({}, 401) : reply(stats)
    if (url.endsWith('/expired')) return reply({}, 401)
  })
  expect(await screen.findByText('Indexed chunks')).toBeTruthy()
  expect(refreshes).toBe(2)
  await expect(request('/api/expired')).rejects.toThrow('Session expired')
  expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeTruthy()
})
