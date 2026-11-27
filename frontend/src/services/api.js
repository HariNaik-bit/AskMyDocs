export async function request(path, options) {
  const response = await fetch(path, options)
  if (response.status === 204) return null
  const body = await response.json().catch(() => null)
  if (!response.ok || body === null) {
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'The request could not be completed.')
  }
  return body
}

export function uploadPdf(file, onStatus) {
  return new Promise((resolve, reject) => {
    const uploadId = crypto.randomUUID()
    const monitor = new AbortController()
    let timer
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `/api/documents/upload?${new URLSearchParams({ filename: file.name, upload_id: uploadId })}`)
    xhr.setRequestHeader('Content-Type', 'application/pdf')
    xhr.responseType = 'json'
    xhr.timeout = 300000
    xhr.upload.onprogress = event => {
      if (event.lengthComputable && event.total > 0) {
        onStatus({ stage: 'uploading', progress: Math.floor(event.loaded * 100 / event.total) })
      }
    }
    async function pollStage() {
      try {
        const response = await fetch(`/api/documents/uploads/${uploadId}`, { signal: monitor.signal, cache: 'no-store' })
        if (response.ok) {
          const { stage } = await response.json()
          if (!monitor.signal.aborted) onStatus({ stage })
        }
      } catch {
        // The upload response remains authoritative if a status request fails.
      } finally {
        if (!monitor.signal.aborted) timer = setTimeout(pollStage, 750)
      }
    }
    xhr.upload.onload = () => {
      onStatus({ stage: 'processing' })
      pollStage()
    }
    xhr.onloadend = () => {
      monitor.abort()
      clearTimeout(timer)
    }
    xhr.onload = () => {
      if (xhr.status === 201 && xhr.response) resolve(xhr.response)
      else reject(new Error(xhr.response?.detail ?? 'The PDF could not be uploaded.'))
    }
    xhr.onerror = () => reject(new Error('The API could not be reached.'))
    xhr.ontimeout = () => reject(new Error('Indexing took too long. Refresh the library before retrying.'))
    xhr.send(file)
  })
}
