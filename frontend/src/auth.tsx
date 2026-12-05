import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'

type OidcDiscovery = {
  authorization_endpoint: string
  token_endpoint: string
  end_session_endpoint?: string
}

type TokenResponse = {
  access_token: string
  token_type: string
  expires_in: number
  refresh_token?: string
  refresh_expires_in?: number
  id_token?: string
}

export type AuthUser = {
  userId: string
  role: string
  projectId: string
  farmId?: string
}

type AuthStatus = 'loading' | 'authenticated' | 'unauthenticated' | 'error'

type AuthContextValue = {
  status: AuthStatus
  user: AuthUser | null
  error: string
  login: () => Promise<void>
  logout: () => Promise<void>
}

type StoredSession = TokenResponse & { expires_at: number }
type PkceTransaction = { state: string; code_verifier: string; redirect_uri: string }

const SESSION_KEY = 'aqua.local.oidc.session'
const TRANSACTION_KEY = 'aqua.local.oidc.pkce'
const UI_ROLES = new Set(['viewer', 'importer', 'qc_reviewer', 'analyst', 'pi', 'system_admin'])

const issuer = import.meta.env.VITE_OIDC_ISSUER_URL ?? 'http://127.0.0.1:8080/realms/aqua-local'
const clientId = import.meta.env.VITE_OIDC_CLIENT_ID ?? 'aqua-research-api'
const scope = import.meta.env.VITE_OIDC_SCOPE ?? 'openid profile'

let discoveryPromise: Promise<OidcDiscovery> | null = null
let refreshPromise: Promise<string | null> | null = null
let callbackExchangePromise: Promise<StoredSession> | null = null

function base64Url(bytes: Uint8Array): string {
  let binary = ''
  bytes.forEach((byte) => { binary += String.fromCharCode(byte) })
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/g, '')
}

function randomString(size = 32): string {
  const bytes = new Uint8Array(size)
  crypto.getRandomValues(bytes)
  return base64Url(bytes)
}

async function sha256(value: string): Promise<ArrayBuffer> {
  return crypto.subtle.digest('SHA-256', new TextEncoder().encode(value))
}

async function codeChallenge(verifier: string): Promise<string> {
  return base64Url(new Uint8Array(await sha256(verifier)))
}

function redirectUri(): string {
  return `${window.location.origin}${window.location.pathname}`
}

function readSession(): StoredSession | null {
  try {
    const value = sessionStorage.getItem(SESSION_KEY)
    return value ? JSON.parse(value) as StoredSession : null
  } catch {
    return null
  }
}

function writeSession(token: TokenResponse): StoredSession {
  const session: StoredSession = { ...token, expires_at: Date.now() + (token.expires_in * 1000) }
  sessionStorage.setItem(SESSION_KEY, JSON.stringify(session))
  return session
}

function clearSession(): void {
  sessionStorage.removeItem(SESSION_KEY)
  sessionStorage.removeItem(TRANSACTION_KEY)
}

function decodePayload(token: string): Record<string, unknown> {
  try {
    const encoded = token.split('.')[1]
    const normalized = encoded.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (encoded.length % 4)) % 4)
    return JSON.parse(atob(normalized)) as Record<string, unknown>
  } catch {
    return {}
  }
}

export function userFromToken(token: string): AuthUser | null {
  const payload = decodePayload(token)
  const roles = Array.isArray(payload.roles) ? payload.roles : []
  const realmRoles = payload.realm_access && typeof payload.realm_access === 'object'
    ? (payload.realm_access as { roles?: unknown }).roles
    : []
  const role = [...roles, ...(Array.isArray(realmRoles) ? realmRoles : [])].find((candidate) => typeof candidate === 'string' && UI_ROLES.has(candidate))
  const userId = typeof payload.sub === 'string' ? payload.sub : ''
  const projectId = typeof payload.project_id === 'string' ? payload.project_id : ''
  if (!userId || !projectId || typeof role !== 'string') return null
  return {
    userId,
    role,
    projectId,
    farmId: typeof payload.farm_id === 'string' ? payload.farm_id : undefined,
  }
}

async function discovery(): Promise<OidcDiscovery> {
  if (!discoveryPromise) {
    discoveryPromise = fetch(`${issuer}/.well-known/openid-configuration`)
      .then(async (response) => {
        if (!response.ok) throw new Error(`OIDC discovery 失敗：HTTP ${response.status}`)
        return response.json() as Promise<OidcDiscovery>
      })
  }
  return discoveryPromise
}

async function exchangeCode(code: string, transaction: PkceTransaction): Promise<StoredSession> {
  const endpoints = await discovery()
  const body = new URLSearchParams({
    grant_type: 'authorization_code',
    client_id: clientId,
    code,
    redirect_uri: transaction.redirect_uri,
    code_verifier: transaction.code_verifier,
  })
  const response = await fetch(endpoints.token_endpoint, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body,
  })
  const payload = await response.json().catch(() => ({}))
  if (!response.ok || typeof payload.access_token !== 'string') {
    throw new Error(`OIDC code 交換失敗：${payload.error_description ?? `HTTP ${response.status}`}`)
  }
  return writeSession(payload as TokenResponse)
}

async function refreshAccessToken(session: StoredSession): Promise<string | null> {
  if (!session.refresh_token) return null
  if (!refreshPromise) {
    refreshPromise = discovery().then(async (endpoints) => {
      const body = new URLSearchParams({
        grant_type: 'refresh_token',
        client_id: clientId,
        refresh_token: session.refresh_token as string,
      })
      const response = await fetch(endpoints.token_endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body,
      })
      const payload = await response.json().catch(() => ({}))
      if (!response.ok || typeof payload.access_token !== 'string') {
        clearSession()
        return null
      }
      return writeSession({ ...session, ...(payload as TokenResponse) }).access_token
    }).finally(() => { refreshPromise = null })
  }
  return refreshPromise
}

export async function getAccessToken(): Promise<string | null> {
  const session = readSession()
  if (!session) return null
  if (session.expires_at > Date.now() + 60_000) return session.access_token
  return refreshAccessToken(session)
}

async function beginLogin(): Promise<void> {
  callbackExchangePromise = null
  const verifier = randomString()
  const state = randomString()
  const callback = redirectUri()
  sessionStorage.setItem(TRANSACTION_KEY, JSON.stringify({ state, code_verifier: verifier, redirect_uri: callback } satisfies PkceTransaction))
  const endpoints = await discovery()
  const params = new URLSearchParams({
    client_id: clientId,
    redirect_uri: callback,
    response_type: 'code',
    scope,
    state,
    code_challenge: await codeChallenge(verifier),
    code_challenge_method: 'S256',
    prompt: 'login',
  })
  window.location.assign(`${endpoints.authorization_endpoint}?${params.toString()}`)
}

async function endSession(): Promise<void> {
  const session = readSession()
  clearSession()
  const endpoints = await discovery().catch(() => null)
  if (session?.id_token && endpoints?.end_session_endpoint) {
    const params = new URLSearchParams({
      id_token_hint: session.id_token,
      post_logout_redirect_uri: redirectUri(),
      client_id: clientId,
    })
    window.location.assign(`${endpoints.end_session_endpoint}?${params.toString()}`)
  }
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>('loading')
  const [user, setUser] = useState<AuthUser | null>(null)
  const [error, setError] = useState('')

  const hydrate = async () => {
    try {
      const params = new URLSearchParams(window.location.search)
      const code = params.get('code')
      const returnedState = params.get('state')
      const errorDescription = params.get('error_description') || params.get('error')
      if (errorDescription) throw new Error(`OIDC 登入取消或失敗：${errorDescription}`)
      if (code) {
        const raw = sessionStorage.getItem(TRANSACTION_KEY)
        const transaction = raw ? JSON.parse(raw) as PkceTransaction : null
        if (!transaction || !returnedState || transaction.state !== returnedState) throw new Error('OIDC state 驗證失敗，已停止登入。')
        callbackExchangePromise ??= exchangeCode(code, transaction)
        await callbackExchangePromise
        sessionStorage.removeItem(TRANSACTION_KEY)
        window.history.replaceState({}, document.title, transaction.redirect_uri)
      }
      const token = await getAccessToken()
      const nextUser = token ? userFromToken(token) : null
      if (!nextUser) {
        clearSession()
        setUser(null)
        setStatus('unauthenticated')
        return
      }
      setUser(nextUser)
      setStatus('authenticated')
      setError('')
    } catch (cause) {
      clearSession()
      setUser(null)
      setStatus('error')
      setError(cause instanceof Error ? cause.message : 'OIDC 登入失敗。')
    }
  }

  useEffect(() => {
    void hydrate()
    const onExpired = () => {
      clearSession()
      setUser(null)
      setStatus('unauthenticated')
      setError('登入已過期，請重新登入。')
    }
    window.addEventListener('aqua:auth-expired', onExpired)
    return () => window.removeEventListener('aqua:auth-expired', onExpired)
  }, [])

  const value = useMemo<AuthContextValue>(() => ({
    status,
    user,
    error,
    login: beginLogin,
    logout: endSession,
  }), [status, user, error])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext)
  if (!value) throw new Error('useAuth 必須在 AuthProvider 內使用。')
  return value
}

export function AuthScreen({ status, error, onLogin }: { status: AuthStatus; error: string; onLogin: () => void }) {
  return <main className="auth-shell"><section className="auth-card"><div className="brand-mark">AQ<span>·</span>LAB</div><div className="kicker">LOCAL OIDC / PKCE</div><h1>先驗證身份，<br /><em>再進入研究資料。</em></h1><p>此環境使用本機 Keycloak 與 Authorization Code + PKCE。資料仍是合成驗收資料，科研結果維持不可發布。</p>{error && <div className="auth-error" role="alert">{error}</div>}<button className="button-primary auth-button" onClick={onLogin} disabled={status === 'loading'}>{status === 'loading' ? '連線檢查中…' : '使用本機 OIDC 登入 ↗'}</button><div className="auth-meta"><span>issuer</span><code>{issuer}</code><span>audience</span><code>{clientId}</code></div><div className="lock-note">SYNTHETIC_ONLY · scientific release locked</div></section></main>
}

