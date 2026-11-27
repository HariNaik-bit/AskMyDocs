let accessToken = null
let refreshTask = null
const listeners = new Set()
const sessionHeader = { 'X-AskMyDocs-Session': '1' }

export function observeSession(listener) {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

function setSession(payload) {
  accessToken = payload?.access_token ?? null
  listeners.forEach(listener => listener(payload?.user ?? null))
  return payload
}

async function errorMessage(response) {
  const body = await response.json().catch(() => null)
  if (typeof body?.detail === 'string') return body.detail
  if (Array.isArray(body?.detail)) return body.detail[0]?.msg ?? 'Check the submitted values.'
  return 'The request could not be completed.'
}

export async function authRequest(path, payload, method = 'POST') {
  const headers = { ...sessionHeader }
  if (payload !== undefined) headers['Content-Type'] = 'application/json'
  if (accessToken) headers.Authorization = `Bearer ${accessToken}`
  const response = await fetch(`/api/auth/${path}`, {
    method, headers, credentials: 'include',
    ...(payload === undefined ? {} : { body: JSON.stringify(payload) }),
  })
  if (!response.ok) throw new Error(await errorMessage(response))
  return response.status === 204 ? null : response.json()
}

export function refreshSession() {
  if (!refreshTask) {
    refreshTask = authRequest('refresh')
      .then(setSession)
      .catch(error => { setSession(null); throw error })
      .finally(() => { refreshTask = null })
  }
  return refreshTask
}

export function login(payload) {
  return authRequest('login', payload).then(setSession)
}

export async function logout() {
  if (refreshTask) await refreshTask.catch(() => {})
  await authRequest('logout')
  setSession(null)
}

export async function changePassword(payload) {
  await authRequest('change-password', payload)
  if (refreshTask) await refreshTask.catch(() => {})
  setSession(null)
}

async function authenticatedFetch(path, options) {
  const send = () => {
    if (!accessToken) return fetch(path, options)
    const headers = new Headers(options?.headers)
    headers.set('Authorization', `Bearer ${accessToken}`)
    return fetch(path, { ...options, headers })
  }
  const tokenUsed = accessToken
  const response = await send()
  if (response.status !== 401 || !tokenUsed) return response
  if (accessToken === tokenUsed) await refreshSession()
  return send()
}

export async function request(path, options) {
  const response = await authenticatedFetch(path, options)
  if (response.status === 204) return null
  if (!response.ok) throw new Error(await errorMessage(response))
  const body = await response.json().catch(() => null)
  if (body === null) throw new Error('The request could not be completed.')
  return body
}

export async function requestBlob(path, signal) {
  const response = await authenticatedFetch(path, { signal, cache: 'no-store' })
  if (!response.ok) throw new Error(await errorMessage(response))
  return response.blob()
}

export function uploadPdf(file, onStatus, allowRetry = true) {
  return new Promise((resolve, reject) => {
    const uploadId = crypto.randomUUID()
    const monitor = new AbortController()
    let timer
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `/api/documents/upload?${new URLSearchParams({ filename: file.name, upload_id: uploadId })}`)
    xhr.setRequestHeader('Content-Type', 'application/pdf')
    const tokenUsed = accessToken
    if (tokenUsed) xhr.setRequestHeader('Authorization', `Bearer ${tokenUsed}`)
    xhr.responseType = 'json'
    xhr.timeout = 300000
    xhr.upload.onprogress = event => {
      if (event.lengthComputable && event.total > 0) {
        onStatus({ stage: 'uploading', progress: Math.floor(event.loaded * 100 / event.total) })
      }
    }
    async function pollStage() {
      try {
        const response = await fetch(`/api/documents/uploads/${uploadId}`, {
          headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
          signal: monitor.signal, cache: 'no-store',
        })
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
      if (xhr.status === 201 && xhr.response) {
        resolve(xhr.response)
      } else if (xhr.status === 401 && tokenUsed && allowRetry) {
        const refreshed = accessToken === tokenUsed ? refreshSession() : Promise.resolve()
        resolve(refreshed.then(() => {
          onStatus({ stage: 'uploading' })
          return uploadPdf(file, onStatus, false)
        }))
      } else {
        reject(new Error(xhr.response?.detail ?? 'The PDF could not be uploaded.'))
      }
    }
    xhr.onerror = () => reject(new Error('The API could not be reached.'))
    xhr.ontimeout = () => reject(new Error('Indexing took too long. Refresh the library before retrying.'))
    xhr.send(file)
  })
}
