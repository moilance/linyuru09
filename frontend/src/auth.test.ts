import { describe, expect, it } from 'vitest'
import { userFromToken } from './auth'

function unsignedToken(payload: Record<string, unknown>): string {
  const encoded = btoa(JSON.stringify(payload)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/g, '')
  return `eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9.${encoded}.signature`
}

describe('local OIDC claim mapping', () => {
  it('maps project, farm and allow-listed role claims for UI identity only', () => {
    expect(userFromToken(unsignedToken({ sub: 'user-1', roles: ['analyst'], project_id: 'SYNTHETIC-PROJECT', farm_id: 'SYN-FARM-01' }))).toEqual({
      userId: 'user-1', role: 'analyst', projectId: 'SYNTHETIC-PROJECT', farmId: 'SYN-FARM-01',
    })
  })

  it('supports Keycloak realm_access roles but rejects incomplete claims', () => {
    expect(userFromToken(unsignedToken({ sub: 'user-2', realm_access: { roles: ['viewer'] }, project_id: 'OTHER-PROJECT' }))).toEqual({
      userId: 'user-2', role: 'viewer', projectId: 'OTHER-PROJECT', farmId: undefined,
    })
    expect(userFromToken(unsignedToken({ sub: 'user-3', roles: ['untrusted-role'], project_id: 'SYNTHETIC-PROJECT' }))).toBeNull()
    expect(userFromToken(unsignedToken({ sub: 'user-4', roles: ['analyst'] }))).toBeNull()
  })
})
