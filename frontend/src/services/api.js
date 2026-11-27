export async function request(path, options) {
  const response = await fetch(path, options)
  if (response.status === 204) return null
  const body = await response.json().catch(() => null)
  if (!response.ok || body === null) {
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'The request could not be completed.')
  }
  return body
}

export function uploadPdf(file, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `/api/documents/upload?filename=${encodeURIComponent(file.name)}`)
    xhr.setRequestHeader('Content-Type', 'application/pdf')
    xhr.responseType = 'json'
    xhr.timeout = 300000
    xhr.upload.onprogress = event => {
      if (event.lengthComputable) onProgress(Math.round(event.loaded * 100 / event.total))
    }
    xhr.upload.onload = () => onProgress(100)
    xhr.onload = () => {
      if (xhr.status === 201 && xhr.response) resolve(xhr.response)
      else reject(new Error(xhr.response?.detail ?? 'The PDF could not be uploaded.'))
    }
    xhr.onerror = () => reject(new Error('The API could not be reached.'))
    xhr.ontimeout = () => reject(new Error('Indexing took too long. Refresh the library before retrying.'))
    xhr.send(file)
  })
}
