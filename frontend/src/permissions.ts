export type Capability = 'read' | 'import' | 'qc' | 'jobs' | 'freeze' | 'admin'

export const ROLE_CAPABILITIES: Record<string, readonly Capability[]> = {
  viewer: ['read'],
  importer: ['read', 'import'],
  qc_reviewer: ['read', 'import', 'qc'],
  analyst: ['read', 'jobs'],
  pi: ['read', 'qc', 'jobs', 'freeze'],
  system_admin: ['read', 'import', 'qc', 'jobs', 'freeze', 'admin'],
}

export const CAPABILITY_LABELS: Record<Capability, string> = {
  read: '查看',
  import: '收件',
  qc: 'QC',
  jobs: '研究工作',
  freeze: '凍結／審核',
  admin: '稽核查詢',
}

export function capabilitiesForRole(role: string): readonly Capability[] {
  return ROLE_CAPABILITIES[role] ?? []
}

export function hasCapability(role: string, capability: Capability): boolean {
  return capabilitiesForRole(role).includes(capability)
}
