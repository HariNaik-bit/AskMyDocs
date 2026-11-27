import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, test } from 'vitest'
import DocumentSidebar from '../src/components/DocumentSidebar'

afterEach(cleanup)

test('reports measured upload progress and an indeterminate embedding stage', () => {
  const props = { documents: [], selected: [] }
  const file = { name: 'observatory.pdf', current: 1, total: 1 }
  const { rerender } = render(<DocumentSidebar {...props} uploadState={{ ...file, stage: 'uploading', progress: 42 }} />)
  expect(screen.getByPlaceholderText('Search uploaded documents...')).toBeTruthy()
  expect(screen.getByRole('progressbar', { name: 'Upload progress' }).value).toBe(42)
  expect(screen.getByRole('button', { name: 'Add PDFs' }).disabled).toBe(true)
  rerender(<DocumentSidebar {...props} uploadState={{ ...file, stage: 'embedding' }} />)
  expect(screen.getByText(/Generating embeddings/)).toBeTruthy()
  expect(screen.getByRole('progressbar', { name: 'PDF processing' }).hasAttribute('value')).toBe(false)
})
