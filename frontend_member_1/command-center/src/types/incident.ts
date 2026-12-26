export type IncidentSeverity = 'low' | 'medium' | 'high' | 'critical';
export type IncidentStatus = 'open' | 'acknowledged' | 'investigating' | 'resolved' | 'review';

export interface AIAnalysisRecord {
  model_name?: string;
  system_prompt_version?: string;
  summary?: string;
  explanation?: string;
  recommended_review?: string;
  threat_score?: number | null;
  confidence?: number | null;
  reason_codes?: string[];
  human_review_required?: boolean;
  [key: string]: unknown;
}

/** Exact PostgreSQL/Neon `incidents` table contract */
export interface IncidentRecord {
  id: string;
  event_id: string;
  camera_id: string;
  event_type: string;
  timestamp: string;
  zone_id: string;
  duration_sec: number;
  confidence: number;
  evidence_uri: string;
  evidence_sha256: string;
  metadata: Record<string, unknown>;
  status: string;
  threat_score: number | null;
  human_review_required: boolean;
  ai_analysis_json: AIAnalysisRecord | null;
  created_at: string;
}

export interface IncidentCardData {
  incident_id: string;
  event_id: string;
  event_type: string;
  title: string;
  severity: IncidentSeverity;
  threat_score: number | null;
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

export interface ThreatSummaryData {
  total_incidents: number;
  average_threat_score: number;
  critical_alerts_count: number;
  high_alerts_count: number;
  active_tracks: number;
  threat_level:
    | 'DEFCON-4 (Normal)'
    | 'DEFCON-3 (Elevated)'
    | 'DEFCON-2 (High Alert)'
    | 'DEFCON-1 (Critical Breach)';
}
