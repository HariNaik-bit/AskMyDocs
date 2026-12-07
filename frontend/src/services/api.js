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

export async function requestChatStream(body, signal, onProgress) {
  const response = await authenticatedFetch('/api/chat/stream', {
    method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
    body: JSON.stringify(body), signal,
  })
  if (!response.ok) throw new Error(await errorMessage(response))
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      let end
      while ((end = buffer.indexOf('\n\n')) >= 0) {
        const [type, data] = buffer.slice(0, end).split('\n')
        buffer = buffer.slice(end + 2)
        if (!data?.startsWith('data: ')) continue
        const payload = JSON.parse(data.slice(6))
        if (type === 'event: final') return payload
        if (type === 'event: error') throw new Error(payload.message)
        if (type === 'event: progress') onProgress(payload.stage)
      }
    }
    throw new Error('The connection ended before the verified answer arrived. Send again to retry.')
  } finally {
    await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}

export function uploadPdf(file, onStatus, allowRetry = true) {
  if (import.meta.env.VITE_DIRECT_SUPABASE_UPLOADS === '1') {
    return uploadDirectPdf(file, onStatus)
  }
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


async function uploadDirectPdf(file, onStatus) {
  const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer())
  const sha256 = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('')
  const collection = '/api/documents/uploads/tickets'
  const ticket = await request(collection, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ filename: file.name, size: file.size, sha256 }),
  })
  await new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('PUT', ticket.upload_url)
    xhr.setRequestHeader('Content-Type', 'application/pdf')
    xhr.timeout = 300000
    // The URL is an upload capability. Do not attach the AskMyDocs bearer token or cookies.
    xhr.upload.onprogress = event => {
      if (event.lengthComputable && event.total > 0) {
        onStatus({ stage: 'uploading', progress: Math.floor(event.loaded * 100 / event.total) })
      }
    }
    xhr.onload = () => xhr.status >= 200 && xhr.status < 300
      ? resolve() : reject(new Error('Private storage rejected the PDF upload.'))
    xhr.onerror = () => reject(new Error('Private storage could not be reached.'))
    xhr.ontimeout = () => reject(new Error('The storage upload timed out.'))
    xhr.send(file)
  })
  onStatus({ stage: 'processing' })
  const path = collection + '/' + encodeURIComponent(ticket.id)
  const started = Date.now()
  let transientRetries = 0
  while (Date.now() - started < 480000) {
    const monitor = new AbortController()
    const poll = setInterval(async () => {
      try {
        const status = await request(path, { signal: monitor.signal, cache: 'no-store' })
        if (!monitor.signal.aborted) onStatus({ stage: status.stage })
      } catch {
        // Finalization remains authoritative if progress polling is interrupted.
      }
    }, 2500)
    try {
      const result = await authenticatedFetch(path + '/finalize', { method: 'POST' })
      if ([502, 503, 504].includes(result.status) && transientRetries < 3) {
        transientRetries += 1
      } else {
        if (!result.ok) throw new Error(await errorMessage(result))
        const payload = await result.json()
        if (payload.id) return payload
      }
    } finally {
      monitor.abort()
      clearInterval(poll)
    }
    await new Promise(resolve => setTimeout(resolve, 2500))
  }
  throw new Error('Indexing is still pending. Refresh the library before starting another upload.')
}
