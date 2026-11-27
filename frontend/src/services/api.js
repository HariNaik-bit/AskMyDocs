export async function request(path, options) {
  const response = await fetch(path, options)
  const body = await response.json()
  if (!response.ok) {
    throw new Error(typeof body.detail === 'string' ? body.detail : 'The request could not be completed.')
  }
  return body
}
