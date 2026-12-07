// @vitest-environment node
import { webcrypto } from 'node:crypto'
import { afterEach, expect, it, vi } from 'vitest'
import { uploadPdf } from './api'

afterEach(() => {
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
})

it('uploads only to the signed private Storage URL and finalizes through the API', async () => {
  vi.stubEnv('VITE_DIRECT_SUPABASE_UPLOADS', '1')
  vi.stubGlobal('crypto', webcrypto)
  const capability = 'https://fixture.supabase.co/storage/v1/object/upload/sign/private-pdfs/file.pdf?token=synthetic'
  const file = { name: 'synthetic.pdf', size: 4, arrayBuffer: async () => new Uint8Array([1, 2, 3, 4]).buffer }
  const open = vi.fn()
  const send = vi.fn()
  const setHeader = vi.fn()
  vi.stubGlobal('XMLHttpRequest', class {
    upload = {}
    open = open
    setRequestHeader = setHeader
    send = value => {
      send(value)
      this.upload.onprogress({ lengthComputable: true, loaded: 4, total: 4 })
      this.status = 200
      this.onload()
    }
  })
  const dispatch = vi.fn()
    .mockResolvedValueOnce(Response.json({ id: 'ticket', upload_url: capability }))
    .mockResolvedValueOnce(Response.json({ id: 'document' }, { status: 201 }))
  vi.stubGlobal('fetch', dispatch)
  const progress = vi.fn()
  await expect(uploadPdf(file, progress)).resolves.toEqual({ id: 'document' })
  expect(dispatch.mock.calls[0][0]).toBe('/api/documents/uploads/tickets')
  expect(JSON.parse(dispatch.mock.calls[0][1].body)).toMatchObject({ filename: file.name, size: 4, sha256: expect.stringMatching(/^[a-f0-9]{64}$/) })
  expect(open).toHaveBeenCalledWith('PUT', capability)
  expect(setHeader.mock.calls).toEqual([['Content-Type', 'application/pdf']])
  expect(send).toHaveBeenCalledWith(file)
  expect(progress).toHaveBeenCalledWith({ stage: 'uploading', progress: 100 })
  expect(dispatch.mock.calls[1][0]).toBe('/api/documents/uploads/tickets/ticket/finalize')
})
