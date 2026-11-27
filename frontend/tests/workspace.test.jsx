import { afterEach, expect, test, vi } from 'vitest'
import { cleanup, render, screen } from '@testing-library/react'
import Workspace from '../src/pages/Workspace'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

test('reports a successful backend connection', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ status: 'ok' }) }))
  render(<Workspace />)
  expect(await screen.findByText('API connected')).toBeTruthy()
})
