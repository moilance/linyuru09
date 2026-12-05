import { getAccessToken } from './auth'

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const accessToken = await getAccessToken()
  if (!accessToken) throw new Error('尚未登入本機 OIDC。')
  const response = await fetch(path, {
    ...init,
    headers: { Authorization: `Bearer ${accessToken}`, ...(init.headers ?? {}) },
  })
  const body = await response.json().catch(() => ({}))
  if (!response.ok) {
    if (response.status === 401) window.dispatchEvent(new Event('aqua:auth-expired'))
    throw new Error(body.detail ?? body.message ?? `API ${response.status}`)
  }
  return body as T
}
