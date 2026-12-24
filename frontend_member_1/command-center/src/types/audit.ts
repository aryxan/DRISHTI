/** Exact PostgreSQL/Neon `audit_logs` table contract */
export interface AuditLogRecord {
  id: string;
  actor_sub: string;
  actor_role: string;
  action: string;
  resource_type: string;
  resource_id: string;
  outcome: string;
  details: Record<string, unknown>;
  created_at: string;
}
