import { afterEach, expect, test, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useState } from 'react'
import AiControls from '../src/components/AiControls'
import { requestChatStream } from '../src/services/api'

afterEach(() => { cleanup(); vi.unstubAllGlobals() })

test('summary controls are scoped to the selected tool', () => {
  function Example() {
    const [options, setOptions] = useState({})
    const [question, setQuestion] = useState('')
    return <><AiControls options={options} setOptions={setOptions} setQuestion={setQuestion} />
      <output>{question}</output></>
  }
  render(<Example />)
  fireEvent.click(screen.getByText(/AI tools/))
  fireEvent.change(screen.getByLabelText('Tool'), { target: { value: 'summary' } })
  expect(screen.getByLabelText('First page')).toBeTruthy()
  expect(screen.getByText('Summarize the selected documents.')).toBeTruthy()
  fireEvent.change(screen.getByLabelText('Tool'), { target: { value: 'comparison' } })
  expect(screen.getByLabelText('Criteria')).toBeTruthy()
  expect(screen.queryByLabelText('First page')).toBeNull()
})

function response(chunks) {
  const encoder = new TextEncoder()
  return {ok: true, body: new ReadableStream({start(stream) {
    chunks.forEach(chunk => stream.enqueue(encoder.encode(chunk)))
    stream.close()
  }})}
}

test('progress events are separate from the verified final answer', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response([
    'event: pro', 'gress\ndata: {"stage":"Verifying evidence"}\n\n',
    'event: final\ndata: {"answer":"Verified answer","citations":[]}\n\n',
  ])))
  const stages = vi.fn()
  const result = await requestChatStream({question: 'Test'}, undefined, stages)
  expect(stages).toHaveBeenCalledWith('Verifying evidence')
  expect(result.answer).toBe('Verified answer')
})

test('an interrupted stream keeps an unverified draft out of the conversation', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response(['event: progress\ndata: {"stage":"Loading"}\n\n'])))
  await expect(requestChatStream({question: 'Test'}, undefined, () => {})).rejects.toThrow('verified answer')
})
