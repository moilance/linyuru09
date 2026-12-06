import { describe, expect, it } from 'vitest'
import { capabilitiesForRole, hasCapability } from './permissions'

describe('role capability matrix', () => {
  it('keeps read-only viewers away from write operations', () => {
    expect(capabilitiesForRole('viewer')).toEqual(['read'])
    expect(hasCapability('viewer', 'import')).toBe(false)
    expect(hasCapability('viewer', 'jobs')).toBe(false)
  })

  it('maps importer, analyst and PI capabilities to backend roles', () => {
    expect(capabilitiesForRole('importer')).toEqual(['read', 'import'])
    expect(capabilitiesForRole('analyst')).toEqual(['read', 'jobs'])
    expect(capabilitiesForRole('pi')).toEqual(['read', 'qc', 'jobs', 'freeze'])
    expect(hasCapability('pi', 'freeze')).toBe(true)
    expect(capabilitiesForRole('system_admin')).toContain('admin')
    expect(hasCapability('system_admin', 'admin')).toBe(true)
  })

  it('fails closed for unknown roles', () => {
    expect(capabilitiesForRole('unknown')).toEqual([])
    expect(hasCapability('unknown', 'read')).toBe(false)
  })
})
