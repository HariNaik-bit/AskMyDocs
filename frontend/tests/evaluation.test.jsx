import { fireEvent, render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import EvaluationResults from '../src/components/EvaluationResults'
import reports from '../src/evaluation-summary.json'

test('switches evaluation modes and distinguishes unmeasured claims', () => {
  render(<EvaluationResults />)
  expect(screen.getByRole('heading', { name: 'Synthetic evaluation' })).toBeTruthy()
  expect(screen.getByText(/Unsupported claim rate Not evaluated/)).toBeTruthy()
  const mock = reports.findIndex(report => report.mode === 'mocked')
  fireEvent.change(screen.getByRole('combobox', { name: 'Evaluation run' }), { target: { value: String(mock) } })
  expect(screen.getByText(/50 of 50 questions evaluated/)).toBeTruthy()
  expect(screen.getByText(/Human-reviewed score: Not evaluated/)).toBeTruthy()
})
