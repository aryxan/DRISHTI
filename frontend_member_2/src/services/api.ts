import { APP_CONFIG, getAuthToken } from '../config/env';
import type { AISummary } from '../types/ai';
import type { AuditLogRecord } from '../types/audit';
import type {
  AIAnalysisRecord,
  Incident,
  IncidentSeverity,
  IncidentStatus,
} from '../types/incident';
import type { OSINTContext } from '../types/osint';
import type { SystemHealthData } from '../types/websocket';
import { mockIncidents } from '../fixtures/mockIncidents';
import { mockAISummaries } from '../fixtures/mockAISummaries';
import {
  buildDynamicOSINTFromIncident,
  buildMockOSINTContext,
} from '../fixtures/mockOSINT';

// The standard API embeds analysis in each incident. Only extended
// installations expose separate summary, OSINT and audit endpoints.
const extendedReads = import.meta.env.VITE_AI_EXTENDED_READS === 'true';

export interface BackendIncidentOut {
  id?: string;
  incident_id?: string;
  event_id: string;
  title?: string;
  camera_id: string;
  event_type?: string;
  timestamp?: string;
  timestamp_start?: string;
  timestamp_end?: string | null;
  zone_id?: string;
  location_name?: string;
  duration_sec?: number;
  confidence: number;
  evidence_uri: string;
  evidence_sha256?: string;
  metadata?: Record<string, unknown>;
  status: string;
  threat_score: number | null;
  severity?: IncidentSeverity;
  reason_codes?: string[];
  human_review_required?: boolean;
  ai_analysis_json?: AIAnalysisRecord | string | null;
  created_at?: string;
}

export interface MutationResult {
  ok: boolean;
  status: number;
  message: string;
}

function getAuthHeader(): Record<string, string> {
  const token = getAuthToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function readErrorDetail(res: Response): Promise<string> {
  try {
    const body = (await res.json()) as { detail?: unknown; message?: unknown };
    if (typeof body?.detail === 'string') return body.detail;
    if (typeof body?.message === 'string') return body.message;
  } catch {
    // ignore JSON parse error
  }
  return res.statusText || `HTTP ${res.status}`;
}

export function deriveSeverity(
  threatScore: number | null | undefined,
  confidence?: number
): IncidentSeverity {
  const score =
    typeof threatScore === 'number'
      ? threatScore
      : typeof confidence === 'number'
      ? Math.round(confidence * 100)
      : 0;
  if (score >= 85) return 'critical';
  if (score >= 65) return 'high';
  if (score >= 40) return 'medium';
  return 'low';
}

export function normalizeStatus(status: string | undefined): IncidentStatus {
  const normalized = (status || 'open').trim().toLowerCase();
  if (
    normalized === 'open' ||
    normalized === 'acknowledged' ||
    normalized === 'investigating' ||
    normalized === 'resolved' ||
    normalized === 'review'
  ) {
    return normalized;
  }
  if (normalized === 'pending_review' || normalized === 'needs_review') {
    return 'review';
  }
  return 'open';
}

export function normalizeEventType(eventType: string | undefined): string {
  return (eventType || 'security_event').trim().toLowerCase().replace(/\s+/g, '_');
}

function parseAIAnalysis(
  raw: AIAnalysisRecord | string | null | undefined
): AIAnalysisRecord | null {
  if (!raw) return null;
  if (typeof raw === 'string') {
    try {
      const parsed = JSON.parse(raw) as AIAnalysisRecord;
      return parsed && typeof parsed === 'object' ? parsed : null;
    } catch {
      return null;
    }
  }
  return typeof raw === 'object' ? raw : null;
}

function formatEventTitle(eventType: string, zoneId?: string): string {
  const cleanType = (eventType || 'security_event')
    .replace(/[_-]+/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase());
  return zoneId ? `${cleanType} — ${zoneId}` : cleanType;
}

export function isRenderableImageUri(uri: string | undefined | null): boolean {
  if (!uri) return false;
  const trimmed = uri.trim();
  if (trimmed.startsWith('data:image/') || trimmed.startsWith('blob:')) return true;
  if (trimmed.startsWith('http://') || trimmed.startsWith('https://')) return true;
  if (
    trimmed.startsWith('/') &&
    (trimmed.includes('/frame') ||
      trimmed.includes('/snapshot') ||
      trimmed.includes('/preview') ||
      trimmed.includes('/evidence') ||
      /\.(png|jpe?g|webp|gif|bmp)(\?.*)?$/i.test(trimmed))
  ) {
    return true;
  }
  return false;
}

export function extractSnapshotPreview(
  evidenceUri: string | undefined,
  metadata?: Record<string, unknown>
): string {
  const candidates = [
    metadata?.snapshot_url,
    metadata?.frame_preview,
    metadata?.thumbnail_url,
    metadata?.image_url,
    metadata?.frame_data_url,
    evidenceUri,
  ];
  for (const candidate of candidates) {
    if (typeof candidate === 'string' && isRenderableImageUri(candidate)) {
      return candidate;
    }
  }
  return '';
}

export function extractGpsCoords(
  source: Record<string, unknown> | undefined | null
): { latitude?: number; longitude?: number } {
  if (!source) return {};
  const toFinite = (val: unknown): number | undefined => {
    if (typeof val === 'number' && Number.isFinite(val)) return val;
    if (typeof val === 'string' && val.trim() !== '') {
      const n = Number(val);
      if (Number.isFinite(n)) return n;
    }
    return undefined;
  };
  const lat =
    toFinite(source.latitude) ?? toFinite(source.gps_lat) ?? toFinite(source.lat);
  const lng =
    toFinite(source.longitude) ??
    toFinite(source.gps_lon) ??
    toFinite(source.lon) ??
    toFinite(source.lng);
  return lat !== undefined && lng !== undefined
    ? { latitude: lat, longitude: lng }
    : {};
}

export function mapBackendIncident(raw: BackendIncidentOut): Incident {
  const aiAnalysis = parseAIAnalysis(raw.ai_analysis_json);
  const rawScore =
    typeof raw.threat_score === 'number'
      ? Math.round(raw.threat_score)
      : typeof aiAnalysis?.threat_score === 'number'
      ? Math.round(aiAnalysis.threat_score)
      : typeof raw.confidence === 'number'
      ? Math.round(raw.confidence * 100)
      : 0;

  const rawReasonCodes = raw.metadata?.reason_codes ?? aiAnalysis?.reason_codes;
  const metaReasonCodes = Array.isArray(rawReasonCodes)
    ? rawReasonCodes.map((x) => String(x))
    : [];

  const eventType = normalizeEventType(raw.event_type);

  return {
    incident_id: raw.incident_id || raw.id || raw.event_id,
    event_id: raw.event_id || raw.incident_id || raw.id || '',
    event_type: eventType,
    title: raw.title || formatEventTitle(eventType, raw.zone_id),
    severity: raw.severity || deriveSeverity(rawScore, raw.confidence),
    threat_score: rawScore,
    confidence: typeof raw.confidence === 'number' ? raw.confidence : 0,
    camera_id: raw.camera_id,
    location_name: raw.location_name || raw.zone_id || 'Unknown Zone',
    zone_id: raw.zone_id,
    duration_sec: typeof raw.duration_sec === 'number' ? raw.duration_sec : undefined,
    timestamp_start:
      raw.timestamp_start || raw.timestamp || raw.created_at || new Date().toISOString(),
    timestamp_end: raw.timestamp_end ?? null,
    created_at: raw.created_at,
    status: normalizeStatus(raw.status),
    reason_codes: raw.reason_codes?.length
      ? raw.reason_codes
      : metaReasonCodes.length
      ? metaReasonCodes
      : [eventType.toUpperCase()],
    evidence_uri: raw.evidence_uri || '',
    evidence_sha256: raw.evidence_sha256,
    human_review_required: Boolean(
      raw.human_review_required ?? aiAnalysis?.human_review_required
    ),
    ai_analysis_json: aiAnalysis,
    metadata: raw.metadata,
  };
}

export function deduplicateIncidents(items: Incident[]): Incident[] {
  const seen = new Map<string, Incident>();
  for (const item of items) {
    const key = item.event_id || item.incident_id;
    if (!key) continue;
    const existing = seen.get(key);
    seen.set(key, existing ? { ...existing, ...item } : item);
  }
  return Array.from(seen.values());
}

/**
 * Converts a backend `ai_analysis_json` block on `BackendIncidentOut` into a structured `AISummary`
 * when the backend does not expose a dedicated `/api/v1/ai/summary/{id}` endpoint.
 */
export function buildAISummaryFromIncident(incident: Incident): AISummary | null {
  const ai = incident.ai_analysis_json;
  if (!ai) return null;

  const summaryText =
    typeof ai.summary === 'string' && ai.summary.trim()
      ? ai.summary
      : typeof ai.explanation === 'string' && ai.explanation.trim()
      ? ai.explanation
      : '';

  if (!summaryText) return null;

  const keyFindings = Array.isArray(ai.key_findings)
    ? ai.key_findings.map(String)
    : incident.reason_codes.map((code) => `Signal detected: ${code.replace(/_/g, ' ')}`);

  if (incident.human_review_required && !keyFindings.some((f) => f.toLowerCase().includes('human'))) {
    keyFindings.push('Human-in-the-loop review flagged by automated triage pipeline.');
  }

  const recommendedActions = Array.isArray(ai.recommended_actions)
    ? ai.recommended_actions.map(String)
    : typeof ai.recommended_review === 'string' && ai.recommended_review.trim()
    ? [ai.recommended_review]
    : ['Perform human-in-the-loop verification of recorded forensic clip.'];

  const score =
    typeof ai.threat_score === 'number' ? Math.round(ai.threat_score) : incident.threat_score;
  const confidence =
    typeof ai.confidence === 'number' ? ai.confidence : incident.confidence;
  const modelVersion =
    typeof ai.model_name === 'string'
      ? ai.system_prompt_version
        ? `${ai.model_name} (${ai.system_prompt_version})`
        : ai.model_name
      : 'DRISHTI-AI';

  return {
    incident_id: incident.incident_id,
    summary_text: summaryText,
    key_findings: keyFindings,
    recommended_actions: recommendedActions,
    threat_score_explanation: {
      overall_score: score,
      primary_factors: incident.reason_codes.map((code) => ({
        factor: code.replace(/_/g, ' '),
        impact: score >= 75 ? 'high' : score >= 45 ? 'medium' : 'low',
        description: `Correlated from CV telemetry (${incident.camera_id} • ${incident.location_name}).`,
      })),
      mitigating_factors: [],
      risk_assessment:
        typeof ai.explanation === 'string' && ai.explanation.trim()
          ? ai.explanation
          : summaryText,
    },
    confidence,
    generated_at: incident.created_at || incident.timestamp_start,
    model_version: modelVersion,
    citations: [
      {
        citation_id: `cit-${incident.event_id}`,
        source_id: incident.event_id,
        source_type: 'cv_event',
        title: `Telemetry Event ${incident.event_id}`,
        snippet: `Camera ${incident.camera_id} (${incident.location_name}) • SHA256: ${
          incident.evidence_sha256 || 'N/A'
        }`,
        timestamp: incident.timestamp_start,
        confidence_score: confidence,
      },
    ],
  };
}

export class IntelligenceAPIService {
  private useMock: boolean;

  constructor(useMock: boolean = APP_CONFIG.demoMode) {
    this.useMock = useMock;
  }

  public setMockMode(enabled: boolean): void {
    this.useMock = enabled;
  }

  public isMockMode(): boolean {
    return this.useMock;
  }

  public async getIncidents(limit = 50, offset = 0): Promise<Incident[]> {
    if (this.useMock) {
      return [...mockIncidents];
    }

    const response = await fetch(
      `${APP_CONFIG.apiBaseUrl}/api/v1/incidents?limit=${limit}&offset=${offset}`,
      {
        headers: {
          'Content-Type': 'application/json',
          ...getAuthHeader(),
        },
      }
    );
    if (!response.ok) {
      const detail = await readErrorDetail(response);
      throw new Error(`HTTP ${response.status}: ${detail}`);
    }
    const data = (await response.json()) as BackendIncidentOut[];
    return Array.isArray(data) ? deduplicateIncidents(data.map(mapBackendIncident)) : [];
  }

  public async getAISummary(
    incidentId: string,
    incidentHint?: Incident | null
  ): Promise<AISummary | null> {
    if (this.useMock) {
      return (
        mockAISummaries[incidentId] ||
        (incidentHint ? buildAISummaryFromIncident(incidentHint) : null)
      );
    }

    if (!extendedReads) return incidentHint ? buildAISummaryFromIncident(incidentHint) : null;
    try {
      const response = await fetch(
        `${APP_CONFIG.apiBaseUrl}/api/v1/ai/summary/${encodeURIComponent(incidentId)}`,
        {
          headers: {
            'Content-Type': 'application/json',
            ...getAuthHeader(),
          },
        }
      );
      if (response.ok) {
        return (await response.json()) as AISummary;
      }
      if (incidentHint) {
        const derived = buildAISummaryFromIncident(incidentHint);
        if (derived) return derived;
      }
      throw new Error(`HTTP ${response.status}: Failed to fetch AI summary`);
    } catch (err) {
      console.warn(`AI summary fallback for ${incidentId}:`, err);
      if (incidentHint) {
        const derived = buildAISummaryFromIncident(incidentHint);
        if (derived) return derived;
      }
      return null;
    }
  }

  public async getOSINTContext(
    incidentId: string,
    incidentHint?: Incident | null
  ): Promise<OSINTContext | null> {
    if (this.useMock) {
      return buildMockOSINTContext(incidentId, incidentHint);
    }

    // 1. Check for backend-embedded OSINT context inside incident metadata
    const metaOsint = incidentHint?.metadata?.osint_context as OSINTContext | undefined;
    if (metaOsint && Array.isArray(metaOsint.cards) && metaOsint.cards.length > 0) {
      return metaOsint;
    }

    // 2. Query extended backend OSINT endpoint if configured
    if (extendedReads) {
      try {
        const response = await fetch(
          `${APP_CONFIG.apiBaseUrl}/api/v1/osint/context/${encodeURIComponent(incidentId)}`,
          {
            headers: {
              'Content-Type': 'application/json',
              ...getAuthHeader(),
            },
          }
        );
        if (response.ok) {
          return (await response.json()) as OSINTContext;
        }
      } catch (err) {
        console.warn(`OSINT context endpoint unavailable for ${incidentId}:`, err);
      }
    }

    // 3. Fallback: synthesize non-hardcoded OSINT context cards from live incident telemetry
    return incidentHint ? buildDynamicOSINTFromIncident(incidentHint) : null;
  }

  public async updateIncidentStatus(
    incidentId: string,
    status: IncidentStatus
  ): Promise<Incident> {
    if (this.useMock) {
      const inc = mockIncidents.find((i) => i.incident_id === incidentId);
      if (inc) {
        inc.status = status;
        return { ...inc };
      }
      throw new Error(`Incident ${incidentId} not found`);
    }

    const url = `${APP_CONFIG.apiBaseUrl}/api/v1/incidents/${encodeURIComponent(incidentId)}/status`;
    let response = await fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...getAuthHeader(),
      },
      body: JSON.stringify({ status }),
    });

    if (response.status === 405) {
      response = await fetch(url, {
        method: 'PATCH',
        headers: {
          'Content-Type': 'application/json',
          ...getAuthHeader(),
        },
        body: JSON.stringify({ status }),
      });
    }

    if (!response.ok) {
      const detail = await readErrorDetail(response);
      throw new Error(`HTTP ${response.status}: ${detail}`);
    }
    const raw = (await response.json()) as BackendIncidentOut;
    return mapBackendIncident(raw);
  }

  public async acknowledgeEvent(eventId: string): Promise<MutationResult> {
    if (this.useMock) {
      return { ok: true, status: 200, message: 'Demo mode acknowledged locally' };
    }

    try {
      const res = await fetch(
        `${APP_CONFIG.apiBaseUrl}/api/v1/events/${encodeURIComponent(eventId)}/acknowledge`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            ...getAuthHeader(),
          },
        }
      );
      if (!res.ok) {
        const detail = await readErrorDetail(res);
        return { ok: false, status: res.status, message: `HTTP ${res.status}: ${detail}` };
      }
      return { ok: true, status: res.status, message: 'Acknowledged on backend' };
    } catch (err) {
      return {
        ok: false,
        status: 0,
        message: err instanceof Error ? err.message : 'Network error',
      };
    }
  }

  public async fetchAuditLogs(limit = 30): Promise<AuditLogRecord[]> {
    if (this.useMock) return [];
    if (!extendedReads) return [];
    try {
      const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/audit-logs?limit=${limit}`, {
        headers: {
          'Content-Type': 'application/json',
          ...getAuthHeader(),
        },
      });
      if (!res.ok) return [];
      const data = (await res.json()) as AuditLogRecord[];
      return Array.isArray(data) ? data : [];
    } catch {
      return [];
    }
  }

  public async fetchHealth(
    activeCamerasCount = 0,
    totalCamerasCount = 0,
    openIncidentsCount = 0
  ): Promise<SystemHealthData> {
    const start = performance.now();
    try {
      const res = await fetch(`${APP_CONFIG.apiBaseUrl}/health`, { cache: 'no-store' });
      const latencyMs = Math.round(performance.now() - start);
      if (!res.ok) {
        return {
          status: 'degraded',
          api_latency_ms: latencyMs,
          fps_global: null,
          gpu_utilization_pct: null,
          active_cameras_count: activeCamerasCount,
          total_cameras_count: totalCamerasCount,
          open_incidents_count: openIncidentsCount,
          uptime_seconds: null,
          checked_at: new Date().toISOString(),
          error: `HTTP ${res.status}`,
        };
      }
      const body = (await res.json()) as Record<string, unknown>;
      const rawStatus = String(body.status || 'ok').toLowerCase();
      return {
        status: rawStatus === 'ok' || rawStatus === 'healthy' ? 'healthy' : 'degraded',
        service: typeof body.service === 'string' ? body.service : 'drishti-backend',
        api_latency_ms: typeof body.api_latency_ms === 'number' ? body.api_latency_ms : latencyMs,
        fps_global: typeof body.fps_global === 'number' ? body.fps_global : null,
        gpu_utilization_pct:
          typeof body.gpu_utilization_pct === 'number' ? body.gpu_utilization_pct : null,
        active_cameras_count: activeCamerasCount,
        total_cameras_count: totalCamerasCount,
        open_incidents_count: openIncidentsCount,
        uptime_seconds: typeof body.uptime_seconds === 'number' ? body.uptime_seconds : null,
        checked_at: new Date().toISOString(),
      };
    } catch (err) {
      return {
        status: 'disconnected',
        api_latency_ms: null,
        fps_global: null,
        gpu_utilization_pct: null,
        active_cameras_count: activeCamerasCount,
        total_cameras_count: totalCamerasCount,
        open_incidents_count: openIncidentsCount,
        uptime_seconds: null,
        checked_at: new Date().toISOString(),
        error: err instanceof Error ? err.message : 'Backend unreachable',
      };
    }
  }
}

export const apiService = new IntelligenceAPIService(APP_CONFIG.demoMode);
