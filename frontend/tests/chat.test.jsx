import { afterEach, expect, test, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import Workspace from '../src/pages/Workspace'

const pdf = { id: 'doc-1', name: 'handbook.pdf', size: 512, page_count: 3, chunk_count: 3 }

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
})

function response(data, ok = true) {
  return { ok, json: async () => data }
}

test('scopes the question and opens the cited page', async () => {
  const citation = { document_id: pdf.id, document_name: pdf.name, page: 2, excerpt: 'The lab opens at 9 a.m.' }
  const fetcher = vi.fn(async (path) => {
    if (path === '/health') return response({ status: 'ok' })
    if (path === '/api/documents') return response([pdf])
    return response({ answer: 'It opens at **9 a.m.**', citations: [citation] })
  })
  vi.stubGlobal('fetch', fetcher)
  render(<Workspace />)
  const checkbox = await screen.findByRole('checkbox', { name: 'Include handbook.pdf in questions' })
  fireEvent.change(screen.getByRole('textbox', { name: 'Ask about your PDFs' }), { target: { value: 'When does the lab open?' } })
  fireEvent.click(checkbox)
  expect(screen.getByRole('button', { name: 'Send question' }).disabled).toBe(true)
  fireEvent.click(checkbox)
  fireEvent.click(screen.getByRole('button', { name: 'Send question' }))
  const sourcePanel = screen.getByRole('complementary', { name: 'Sources and PDF preview' })
  expect(await within(sourcePanel).findByText(citation.excerpt)).toBeTruthy()
  expect(within(sourcePanel).getByRole('img').getAttribute('src')).toBe('/api/documents/doc-1/pages/2')
  expect(JSON.parse(fetcher.mock.calls.find(([url]) => url === '/api/chat/ask')[1].body)).toEqual({
    question: 'When does the lab open?', document_ids: [pdf.id], previous_questions: [],
  })
  fireEvent.click(screen.getByRole('button', { name: 'Clear chat' }))
  expect(screen.queryByText(citation.excerpt)).toBeNull()
})

test('reports backend errors in chat and keeps the question for retry', async () => {
  vi.stubGlobal('fetch', vi.fn(async path => {
    if (path === '/health') return response({ status: 'ok' })
    if (path === '/api/documents') return response([pdf])
    return response({ detail: 'Gemini quota unavailable.' }, false)
  }))
  render(<Workspace />)
  await screen.findByText('API connected')
  const input = screen.getByRole('textbox', { name: 'Ask about your PDFs' })
  fireEvent.change(input, { target: { value: 'When does the lab open?' } })
  fireEvent.click(screen.getByRole('button', { name: 'Send question' }))
  expect(await screen.findByRole('alert')).toBeTruthy()
  expect(input.value).toBe('When does the lab open?')
})
