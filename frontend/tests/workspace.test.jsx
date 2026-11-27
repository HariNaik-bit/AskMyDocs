import { afterEach, expect, test, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import Workspace from '../src/pages/Workspace'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
})

test('reports a successful backend connection and saves the theme preference', async () => {
  vi.stubGlobal('fetch', vi.fn(async path => ({
    ok: true,
    json: async () => path === '/health' ? { status: 'ok' } : [],
  })))
  render(<Workspace />)
  expect(await screen.findByText('API connected')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Use dark mode' }))
  expect(localStorage.getItem('askmydocs-theme')).toBe('dark')
  expect(screen.getByRole('button', { name: 'Use light mode' })).toBeTruthy()
})

test('shows when the backend is unavailable', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('Offline')))
  render(<Workspace />)
  expect(await screen.findByText('API unavailable')).toBeTruthy()
})
