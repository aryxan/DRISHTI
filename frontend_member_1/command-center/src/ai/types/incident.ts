export type IncidentSeverity = 'low' | 'medium' | 'high' | 'critical';
export type IncidentStatus = 'open' | 'acknowledged' | 'investigating' | 'resolved' | 'review';

export interface AIAnalysisRecord {
  model_name?: string;
  system_prompt_version?: string;
  summary?: string;
  explanation?: string;
  recommended_review?: string;
  recommended_actions?: string[];
  key_findings?: string[];
  threat_score?: number | null;
  confidence?: number | null;
  reason_codes?: string[];
  human_review_required?: boolean;
  [key: string]: unknown;
}

export interface Incident {
  incident_id: string;
  event_id: string;
  event_type?: string;
  title: string;
  severity: IncidentSeverity;
  threat_score: number;
  confidence: number;
  camera_id: string;
  location_name: string;
  zone_id?: string;
  duration_sec?: number;
  timestamp_start: string;
  timestamp_end: string | null;
  created_at?: string;
  status: IncidentStatus;
  reason_codes: string[];
  evidence_uri: string;
  evidence_sha256?: string;
  human_review_required?: boolean;
  ai_analysis_json?: AIAnalysisRecord | null;
  metadata?: Record<string, unknown>;
}

export interface IncidentFilterOptions {
  searchQuery: string;
  severities: IncidentSeverity[];
  statuses: IncidentStatus[];
  camera_id: string;
  minThreatScore: number;
  selectedReasonCode: string | null;
}
