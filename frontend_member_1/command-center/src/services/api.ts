import { APP_CONFIG, getAuthToken } from '../config/env';
import { supportsDashboardRead } from './securityApi';
import type { AuditLogRecord } from '../types/audit';
import type { CameraCardData, CameraQuarantineRecord } from '../types/camera';
import type {
  AIAnalysisRecord,
  IncidentCardData,
  IncidentSeverity,
  IncidentStatus,
} from '../types/incident';
import type { SystemHealthData } from '../types/websocket';
import mockCameras from '../fixtures/mockCameras.json';
import mockIncidents from '../fixtures/mockIncidents.json';

export interface BackendIncidentOut {
  id?: string;
  incident_id?: string;
  event_id: string;
  title?: string;
  camera_id: string;
  event_type: string;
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

export interface IncidentsFetchResult {
  incidents: IncidentCardData[];
  error: string | null;
  statusCode: number | null;
  authRequired: boolean;
}

export interface CamerasFetchResult {
  cameras: CameraCardData[];
  source: 'backend' | 'derived' | 'demo';
  error: string | null;
}

export interface AuditLogsFetchResult {
  logs: AuditLogRecord[];
  available: boolean;
  error: string | null;
}

export interface MutationResult {
  ok: boolean;
  status: number;
  message: string;
}

export interface QuarantineResponse {
  status: string;
  camera_id: string;
  reason: string;
  quarantined_by: string;
  network_hook_status: string;
  timestamp: string;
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
  if (/\.(mp4|m4v|webm|mov)([?#]|$)/i.test(trimmed)) return false;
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

export function mapBackendIncident(raw: BackendIncidentOut): IncidentCardData {
  const aiAnalysis = parseAIAnalysis(raw.ai_analysis_json);
  const rawScore =
    typeof raw.threat_score === 'number'
      ? Math.round(raw.threat_score)
      : typeof aiAnalysis?.threat_score === 'number'
      ? Math.round(aiAnalysis.threat_score)
      : null;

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
      : [eventType],
    evidence_uri: raw.evidence_uri || '',
    evidence_sha256: raw.evidence_sha256,
    human_review_required: Boolean(
      raw.human_review_required ?? aiAnalysis?.human_review_required
    ),
    ai_analysis_json: aiAnalysis,
    metadata: raw.metadata,
  };
}

export function deduplicateIncidents(items: IncidentCardData[]): IncidentCardData[] {
  const seen = new Map<string, IncidentCardData>();
  for (const item of items) {
    const key = item.event_id || item.incident_id;
    if (!key) continue;
    const existing = seen.get(key);
    seen.set(key, existing ? { ...existing, ...item } : item);
  }
  return Array.from(seen.values());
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

export function deriveCamerasFromIncidents(
  incidents: IncidentCardData[],
  quarantines: CameraQuarantineRecord[] = []
): CameraCardData[] {
  const cameraMap = new Map<string, CameraCardData>();

  // Always register the primary Edge Camera Node (CAM-MOBILE-01 / ZONE-ENTRY-A)
  cameraMap.set('CAM-MOBILE-01', {
    camera_id: 'CAM-MOBILE-01',
    camera_name: 'Edge Camera Node (Mobile-01)',
    location_name: 'ZONE-ENTRY-A',
    zone_id: 'ZONE-ENTRY-A',
    stream_status: 'online',
    fps: null,
    resolution_width: null,
    resolution_height: null,
    active_track_count: 0,
    latest_event_type: 'awaiting_ingest',
    latest_event_time: null,
    thumbnail_url: '',
    stream_url: APP_CONFIG.edgeNodeUrl,
    is_edge_node: true,
    edge_node_url: APP_CONFIG.edgeNodeUrl,
    latitude: 28.6135,
    longitude: 77.209,
  });

  // Register gate node (cam-gate-01) so frame polling starts even before an incident is ingested
  cameraMap.set('cam-gate-01', {
    camera_id: 'cam-gate-01',
    camera_name: 'Perimeter Gate Camera (Gate-01)',
    location_name: 'ZONE-GATE-01',
    zone_id: 'ZONE-GATE-01',
    stream_status: 'online',
    fps: null,
    resolution_width: null,
    resolution_height: null,
    active_track_count: 0,
    latest_event_type: 'awaiting_ingest',
    latest_event_time: null,
    thumbnail_url: '',
    stream_url: '',
    latitude: 28.6141,
    longitude: 77.2096,
  });

  for (const inc of incidents) {
    const existing = cameraMap.get(inc.camera_id);
    const snapshot = extractSnapshotPreview(inc.evidence_uri, inc.metadata);
    const { latitude: metaLat, longitude: metaLng } = extractGpsCoords(inc.metadata);
    const metaFps = typeof inc.metadata?.fps === 'number' ? inc.metadata.fps : null;

    if (!existing) {
      cameraMap.set(inc.camera_id, {
        camera_id: inc.camera_id,
        camera_name:
          inc.camera_id === 'CAM-MOBILE-01'
            ? 'Edge Camera Node (Mobile-01)'
            : `Camera ${inc.camera_id}`,
        location_name: inc.location_name || inc.zone_id || 'Monitored Zone',
        zone_id: inc.zone_id,
        stream_status: 'online',
        fps: metaFps,
        resolution_width: null,
        resolution_height: null,
        active_track_count: inc.status === 'open' ? 1 : 0,
        latest_event_type: inc.reason_codes[0] || inc.event_type,
        latest_event_time: inc.timestamp_start,
        latest_event_id: inc.event_id,
        latest_evidence_sha256: inc.evidence_sha256 ?? null,
        thumbnail_url: snapshot,
        stream_url: inc.evidence_uri || '',
        is_edge_node: inc.camera_id === 'CAM-MOBILE-01',
        edge_node_url: inc.camera_id === 'CAM-MOBILE-01' ? APP_CONFIG.edgeNodeUrl : undefined,
        latitude: metaLat,
        longitude: metaLng,
      });
    } else {
      const isNewer =
        !existing.latest_event_time ||
        new Date(inc.timestamp_start).getTime() > new Date(existing.latest_event_time).getTime();

      if (isNewer) {
        existing.latest_event_type = inc.reason_codes[0] || inc.event_type;
        existing.latest_event_time = inc.timestamp_start;
        existing.latest_event_id = inc.event_id;
        existing.latest_evidence_sha256 = inc.evidence_sha256 ?? null;
        if (snapshot) existing.thumbnail_url = snapshot;
        if (inc.zone_id) existing.zone_id = inc.zone_id;
        if (inc.location_name) existing.location_name = inc.location_name;
      }
      if (inc.status === 'open') {
        existing.active_track_count += 1;
      }
      if (metaLat !== undefined && metaLng !== undefined) {
        existing.latitude = metaLat;
        existing.longitude = metaLng;
      }
      if (metaFps !== null) {
        existing.fps = metaFps;
      }
    }
  }

  for (const q of quarantines) {
    if (q.status?.toLowerCase() === 'quarantined' || q.status?.toLowerCase() === 'active') {
      const cam = cameraMap.get(q.camera_id);
      if (cam) {
        cam.stream_status = 'quarantined';
        cam.is_quarantined = true;
        cam.quarantine_record = q;
      }
    }
  }

  return Array.from(cameraMap.values());
}

export type CameraFrameFetchResult =
  | {
      ok: true;
      objectUrl: string;
      evidenceSha256: string | null;
      timestamp: string | null;
      fps: number | null;
    }
  | {
      ok: false;
      status: number;
      error: string;
    };

export interface EventEvidenceResult {
  event_id: string;
  evidence_available: boolean;
  evidence_url: string | null;
  expires_in: number;
  mime_type?: string;
  is_blob_url?: boolean;
}

export const apiService = {
  async fetchCameraFrameBlob(
    cameraId: string,
    options?: { timeoutMs?: number; signal?: AbortSignal }
  ): Promise<CameraFrameFetchResult> {
    if (APP_CONFIG.demoMode) {
      return { ok: false, status: 0, error: 'Demo mode active' };
    }
    const timeoutMs = options?.timeoutMs ?? 2500;
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), timeoutMs);
    const onExternalAbort = () => controller.abort();
    options?.signal?.addEventListener('abort', onExternalAbort, { once: true });

    try {
      const res = await fetch(
        `${APP_CONFIG.apiBaseUrl}/api/v1/cameras/${encodeURIComponent(cameraId)}/frame`,
        {
          // A stable URL allows reuse of CORS preflight responses only.
          cache: 'no-store',
          headers: getAuthHeader(),
          signal: controller.signal,
        }
      );
      if (!res.ok) {
        return {
          ok: false,
          status: res.status,
          error: res.status === 404 ? 'No live frame uploaded yet' : `HTTP ${res.status}`,
        };
      }
      const blob = await res.blob();
      if (!blob.size) {
        return { ok: false, status: 204, error: 'Empty frame payload' };
      }
      const fpsHeader = res.headers.get('X-Frame-Fps');
      const parsedFps = fpsHeader ? Number(fpsHeader) : NaN;
      return {
        ok: true,
        objectUrl: URL.createObjectURL(blob),
        evidenceSha256: res.headers.get('X-Evidence-Sha256'),
        timestamp: res.headers.get('X-Frame-Timestamp'),
        fps: Number.isFinite(parsedFps) && parsedFps > 0 ? parsedFps : null,
      };
    } catch (err) {
      const isAbort = err instanceof DOMException && err.name === 'AbortError';
      return {
        ok: false,
        status: 0,
        error: isAbort
          ? 'Frame request timed out'
          : err instanceof Error
          ? err.message
          : 'Frame fetch failed',
      };
    } finally {
      window.clearTimeout(timer);
      options?.signal?.removeEventListener('abort', onExternalAbort);
    }
  },

  async fetchIncidents(limit = 50, offset = 0): Promise<IncidentsFetchResult> {
    if (APP_CONFIG.demoMode) {
      return {
        incidents: mockIncidents as unknown as IncidentCardData[],
        error: null,
        statusCode: 200,
        authRequired: false,
      };
    }

    try {
      const res = await fetch(
        `${APP_CONFIG.apiBaseUrl}/api/v1/incidents?limit=${limit}&offset=${offset}`,
        {
          headers: {
            'Content-Type': 'application/json',
            ...getAuthHeader(),
          },
        }
      );

      if (res.status === 401 || res.status === 403) {
        const detail = await readErrorDetail(res);
        return {
          incidents: [],
          error: `HTTP ${res.status}: ${detail}`,
          statusCode: res.status,
          authRequired: true,
        };
      }

      if (!res.ok) {
        const detail = await readErrorDetail(res);
        return {
          incidents: [],
          error: `HTTP ${res.status}: ${detail}`,
          statusCode: res.status,
          authRequired: false,
        };
      }

      const data = (await res.json()) as BackendIncidentOut[];
      const mapped = Array.isArray(data) ? deduplicateIncidents(data.map(mapBackendIncident)) : [];
      return { incidents: mapped, error: null, statusCode: res.status, authRequired: false };
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Network error';
      return {
        incidents: [],
        error: `Unable to reach backend incidents endpoint: ${message}`,
        statusCode: null,
        authRequired: false,
      };
    }
  },

  async fetchCameraQuarantines(): Promise<CameraQuarantineRecord[]> {
    if (APP_CONFIG.demoMode || !supportsDashboardRead('/api/v1/security/cameras/quarantines')) return [];
    try {
      const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/security/cameras/quarantines`, {
        headers: {
          'Content-Type': 'application/json',
          ...getAuthHeader(),
        },
      });
      if (!res.ok) return [];
      const data = (await res.json()) as CameraQuarantineRecord[];
      return Array.isArray(data) ? data : [];
    } catch {
      return [];
    }
  },

  async fetchCameras(fallbackIncidents: Promise<IncidentCardData[]> | IncidentCardData[] = []): Promise<CamerasFetchResult> {
    if (APP_CONFIG.demoMode) {
      return {
        cameras: mockCameras as unknown as CameraCardData[],
        source: 'demo',
        error: null,
      };
    }

    try {
      if (!supportsDashboardRead('/api/v1/cameras')) {
        const [incidents, quarantines] = await Promise.all([fallbackIncidents, this.fetchCameraQuarantines()]);
        return { cameras: deriveCamerasFromIncidents(incidents, quarantines), source: 'derived', error: null };
      }
      const [camRes, quarantines] = await Promise.all([
        fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/cameras`, {
          headers: {
            'Content-Type': 'application/json',
            ...getAuthHeader(),
          },
        }),
        this.fetchCameraQuarantines(),
      ]);

      if (camRes.ok) {
        const data = (await camRes.json()) as CameraCardData[];
        if (Array.isArray(data)) {
          return { cameras: data, source: 'backend', error: null };
        }
      }

      const derived = deriveCamerasFromIncidents(await fallbackIncidents, quarantines);
      return {
        cameras: derived,
        source: 'derived',
        error:
          camRes.status === 404
            ? null
            : `Camera roster endpoint returned HTTP ${camRes.status}; showing live nodes derived from incidents & Edge Node.`,
      };
    } catch (err) {
      const derived = deriveCamerasFromIncidents(await fallbackIncidents);
      return {
        cameras: derived,
        source: 'derived',
        error:
          err instanceof Error
            ? `Camera roster unreachable (${err.message}); showing Edge Node & incident-derived cameras.`
            : null,
      };
    }
  },

  async fetchAuditLogs(limit = 30): Promise<AuditLogsFetchResult> {
    if (APP_CONFIG.demoMode || !supportsDashboardRead('/api/v1/audit-logs')) {
      return { logs: [], available: false, error: null };
    }
    try {
      const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/audit-logs?limit=${limit}`, {
        headers: {
          'Content-Type': 'application/json',
          ...getAuthHeader(),
        },
      });
      if (res.status === 404) {
        return { logs: [], available: false, error: null };
      }
      if (!res.ok) {
        const detail = await readErrorDetail(res);
        return { logs: [], available: false, error: `HTTP ${res.status}: ${detail}` };
      }
      const data = (await res.json()) as AuditLogRecord[];
      return { logs: Array.isArray(data) ? data : [], available: true, error: null };
    } catch (err) {
      return {
        logs: [],
        available: false,
        error: err instanceof Error ? err.message : 'Network error',
      };
    }
  },

  async acknowledgeEvent(eventId: string): Promise<MutationResult> {
    if (APP_CONFIG.demoMode) {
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
        return {
          ok: false,
          status: res.status,
          message:
            res.status === 404
              ? 'HTTP 404: Backend does not expose POST /api/v1/events/{id}/acknowledge yet.'
              : `HTTP ${res.status}: ${detail}`,
        };
      }
      return { ok: true, status: res.status, message: 'Acknowledged on backend' };
    } catch (err) {
      return {
        ok: false,
        status: 0,
        message: err instanceof Error ? err.message : 'Network error',
      };
    }
  },

  async updateIncidentStatus(incidentId: string, status: IncidentStatus): Promise<MutationResult> {
    if (APP_CONFIG.demoMode) {
      return { ok: true, status: 200, message: 'Demo mode status updated locally' };
    }

    try {
      const res = await fetch(
        `${APP_CONFIG.apiBaseUrl}/api/v1/incidents/${encodeURIComponent(incidentId)}/status`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            ...getAuthHeader(),
          },
          body: JSON.stringify({ status }),
        }
      );
      if (!res.ok) {
        const detail = await readErrorDetail(res);
        return {
          ok: false,
          status: res.status,
          message:
            res.status === 404
              ? 'HTTP 404: Backend does not expose POST /api/v1/incidents/{id}/status yet.'
              : `HTTP ${res.status}: ${detail}`,
        };
      }
      return { ok: true, status: res.status, message: `Status updated to ${status}` };
    } catch (err) {
      return {
        ok: false,
        status: 0,
        message: err instanceof Error ? err.message : 'Network error',
      };
    }
  },

  async quarantineCamera(
    cameraId: string,
    reason: string
  ): Promise<{ ok: boolean; status?: number; data?: QuarantineResponse; error?: string }> {
    if (APP_CONFIG.demoMode) {
      return {
        ok: true,
        status: 200,
        data: {
          status: 'quarantined',
          camera_id: cameraId,
          reason,
          quarantined_by: 'demo-operator',
          network_hook_status: 'simulated',
          timestamp: new Date().toISOString(),
        },
      };
    }

    try {
      const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/security/cameras/quarantine`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...getAuthHeader(),
        },
        body: JSON.stringify({ camera_id: cameraId, reason }),
      });

      if (!res.ok) {
        const detail = await readErrorDetail(res);
        return {
          ok: false,
          status: res.status,
          error: `HTTP ${res.status}: ${detail}`,
        };
      }

      const data = (await res.json()) as QuarantineResponse;
      return { ok: true, status: res.status, data };
    } catch (err) {
      return {
        ok: false,
        error: err instanceof Error ? err.message : 'Network error during quarantine request',
      };
    }
  },

  async releaseCameraQuarantine(
    cameraId: string
  ): Promise<{ ok: boolean; status?: number; error?: string }> {
    if (APP_CONFIG.demoMode) {
      return { ok: true, status: 200 };
    }

    try {
      const res = await fetch(
        `${APP_CONFIG.apiBaseUrl}/api/v1/security/cameras/${encodeURIComponent(cameraId)}/release`,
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
        return {
          ok: false,
          status: res.status,
          error:
            res.status === 404
              ? 'HTTP 404: Backend does not expose camera quarantine release endpoint yet.'
              : `HTTP ${res.status}: ${detail}`,
        };
      }
      return { ok: true, status: res.status };
    } catch (err) {
      return {
        ok: false,
        error: err instanceof Error ? err.message : 'Network error during release request',
      };
    }
  },

  async fetchHealth(
    activeCamerasCount = 0,
    totalCamerasCount = 0,
    openIncidentsCount = 0
  ): Promise<SystemHealthData> {
    const attemptFetch = async (): Promise<Response> =>
      fetch(`${APP_CONFIG.apiBaseUrl}/health`, { cache: 'no-store' });

    const start = performance.now();
    try {
      let res: Response;
      try {
        res = await attemptFetch();
      } catch {
        await new Promise((r) => window.setTimeout(r, 700));
        res = await attemptFetch();
      }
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
        api_latency_ms:
          typeof body.api_latency_ms === 'number' ? body.api_latency_ms : latencyMs,
        fps_global: typeof body.fps_global === 'number' ? body.fps_global : null,
        gpu_utilization_pct:
          typeof body.gpu_utilization_pct === 'number' ? body.gpu_utilization_pct : null,
        active_cameras_count:
          typeof body.active_cameras_count === 'number'
            ? body.active_cameras_count
            : activeCamerasCount,
        total_cameras_count:
          typeof body.total_cameras_count === 'number'
            ? body.total_cameras_count
            : totalCamerasCount,
        open_incidents_count:
          typeof body.open_incidents_count === 'number'
            ? body.open_incidents_count
            : openIncidentsCount,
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
  },

  async fetchEventEvidence(
    eventId: string,
    signal?: AbortSignal
  ): Promise<EventEvidenceResult> {
    const res = await fetch(
      `${APP_CONFIG.apiBaseUrl}/api/v1/events/${encodeURIComponent(eventId)}/evidence`,
      {
        headers: {
          ...getAuthHeader(),
        },
        signal,
      }
    );

    if (!res.ok) {
      const detail = await readErrorDetail(res);
      throw new Error(`HTTP ${res.status}: ${detail}`);
    }

    const contentType = (res.headers.get('Content-Type') || '').toLowerCase();
    if (contentType.includes('application/json')) {
      const data = (await res.json()) as {
        event_id?: string;
        evidence_available?: boolean;
        evidence_url?: string | null;
        expires_in?: number;
      };
      return {
        event_id: data.event_id || eventId,
        evidence_available: Boolean(data.evidence_available && data.evidence_url),
        evidence_url: data.evidence_url ?? null,
        expires_in: typeof data.expires_in === 'number' ? data.expires_in : 0,
        mime_type: /\.(png|jpe?g|webp|gif)([?#]|$)/i.test(data.evidence_url || '') ? 'image/*' : 'video/mp4',
        is_blob_url: false,
      };
    }

    const blob = await res.blob();
    if (!blob.size) {
      throw new Error('Empty media payload');
    }
    const objectUrl = URL.createObjectURL(blob);
    return {
      event_id: eventId,
      evidence_available: true,
      evidence_url: objectUrl,
      expires_in: 0,
      mime_type: blob.type || contentType || 'video/mp4',
      is_blob_url: true,
    };
  },
};
