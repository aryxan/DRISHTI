import React, { createContext, useContext, useState, useEffect, useCallback, useMemo, useRef } from 'react';
import { APP_CONFIG, getAuthToken } from '../config/env';
import {
  getMediaMtxConfig,
  saveMediaMtxConfig,
  type MediaMtxConfig,
} from '../config/mediamtx';
import type { AuditLogRecord } from '../types/audit';
import type { CameraCardData } from '../types/camera';
import type { IncidentCardData, IncidentSeverity, IncidentStatus, ThreatSummaryData } from '../types/incident';
import type {
  SyncConnectionStatus,
  SystemHealthData,
  WSConnectionState,
  WebSocketMessage,
} from '../types/websocket';
import {
  apiService,
  deduplicateIncidents,
  extractSnapshotPreview,
  mapBackendIncident,
  normalizeEventType,
  type BackendIncidentOut,
} from '../services/api';
import { wsService } from '../services/websocket';

export interface TimelineEvent {
  event_id: string;
  incident_id?: string;
  camera_id: string;
  camera_name: string;
  location_name: string;
  event_type: string;
  timestamp: string;
  severity: IncidentSeverity;
  description: string;
}

export interface ToastAlert {
  id: string;
  title: string;
  message: string;
  severity: IncidentSeverity;
  timestamp: string;
}

interface CommandCenterContextType {
  cameras: CameraCardData[];
  camerasSource: 'backend' | 'derived' | 'demo';
  incidents: IncidentCardData[];
  incidentsError: string | null;
  authRequired: boolean;
  isLoading: boolean;
  events: TimelineEvent[];
  auditLogs: AuditLogRecord[];
  auditLogsAvailable: boolean;
  auditLogsError: string | null;
  health: SystemHealthData | null;
  selectedIncident: IncidentCardData | null;
  selectedCamera: CameraCardData | null;
  toasts: ToastAlert[];
  wsState: WSConnectionState;
  syncStatus: SyncConnectionStatus;
  isSyncing: boolean;
  lastSyncedAt: string | null;
  wsLatencyMs: number | null;
  isOnline: boolean;
  isStale: boolean;
  newlyReceivedIds: Set<string>;
  liveFeedsActive: boolean;
  setLiveFeedsActive: (active: boolean) => void;
  isMockMode: boolean;
  threatSummary: ThreatSummaryData;
  filterSeverity: IncidentSeverity | 'ALL';
  filterStatus: IncidentStatus | 'ALL';
  mediamtxConfig: MediaMtxConfig;
  updateMediaMtxConfig: (next: Partial<MediaMtxConfig>) => void;
  setSelectedIncident: (inc: IncidentCardData | null) => void;
  setSelectedCamera: (cam: CameraCardData | null) => void;
  setFilterSeverity: (sev: IncidentSeverity | 'ALL') => void;
  setFilterStatus: (st: IncidentStatus | 'ALL') => void;
  acknowledgeIncident: (incidentId: string) => Promise<void>;
  updateIncidentStatus: (incidentId: string, status: IncidentStatus) => Promise<void>;
  quarantineCamera: (cameraId: string, reason: string) => Promise<boolean>;
  releaseCameraQuarantine: (cameraId: string) => Promise<boolean>;
  dismissToast: (id: string) => void;
  toggleMockMode: () => void;
  reconnectWebSocket: () => void;
  refreshData: () => Promise<void>;
}

const FRAME_STALE_THRESHOLD_MS = 4500;
const FRAME_POLL_INTERVAL_MS = 1000;
const FRAME_404_BACKOFF_MS = 15000;
const FRAME_REQUEST_TIMEOUT_MS = 3500;

const CommandCenterContext = createContext<CommandCenterContextType | undefined>(undefined);

export const CommandCenterProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [cameras, setCameras] = useState<CameraCardData[]>([]);
  const [camerasSource, setCamerasSource] = useState<'backend' | 'derived' | 'demo'>('derived');
  const [incidents, setIncidents] = useState<IncidentCardData[]>([]);
  const [incidentsError, setIncidentsError] = useState<string | null>(null);
  const [authRequired, setAuthRequired] = useState<boolean>(false);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [events, setEvents] = useState<TimelineEvent[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogRecord[]>([]);
  const [auditLogsAvailable, setAuditLogsAvailable] = useState<boolean>(false);
  const [auditLogsError, setAuditLogsError] = useState<string | null>(null);
  const [health, setHealth] = useState<SystemHealthData | null>(null);
  const [selectedIncident, setSelectedIncident] = useState<IncidentCardData | null>(null);
  const [selectedCamera, setSelectedCamera] = useState<CameraCardData | null>(null);
  const [toasts, setToasts] = useState<ToastAlert[]>([]);
  const [wsState, setWsState] = useState<WSConnectionState>(wsService.getState());
  const [wsLatencyMs, setWsLatencyMs] = useState<number | null>(wsService.getLatencyMs());
  const [isSyncing, setIsSyncing] = useState<boolean>(false);
  const [lastSyncedAt, setLastSyncedAt] = useState<string | null>(null);
  const [isOnline, setIsOnline] = useState<boolean>(
    typeof navigator !== 'undefined' ? navigator.onLine : true
  );
  const [newlyReceivedIds, setNewlyReceivedIds] = useState<Set<string>>(() => new Set());
  const [liveFeedsActive, setLiveFeedsActive] = useState<boolean>(true);
  const [isMockMode, setIsMockMode] = useState<boolean>(wsService.isMockMode());
  const [filterSeverity, setFilterSeverity] = useState<IncidentSeverity | 'ALL'>('ALL');
  const [filterStatus, setFilterStatus] = useState<IncidentStatus | 'ALL'>('ALL');
  const [mediamtxConfig, setMediamtxConfig] = useState<MediaMtxConfig>(() => getMediaMtxConfig());

  const updateMediaMtxConfig = useCallback((next: Partial<MediaMtxConfig>) => {
    const saved = saveMediaMtxConfig(next);
    setMediamtxConfig(saved);
  }, []);

  const toastTimersRef = useRef<Map<string, number>>(new Map());
  const camerasRef = useRef<CameraCardData[]>([]);
  camerasRef.current = cameras;
  const wsStateRef = useRef<WSConnectionState>(wsState);
  wsStateRef.current = wsState;
  const frameBlobUrlsRef = useRef<Map<string, string>>(new Map());
  const lastFrameSigRef = useRef<Map<string, string>>(new Map());
  const inFlightFramesRef = useRef<Set<string>>(new Set());
  const frameBackoffUntilRef = useRef<Map<string, number>>(new Map());
  const frameAbortControllersRef = useRef<Map<string, AbortController>>(new Map());

  const revokeCameraBlob = useCallback((cameraId: string) => {
    const key = cameraId.toLowerCase();
    const prevUrl = frameBlobUrlsRef.current.get(key);
    if (prevUrl) {
      URL.revokeObjectURL(prevUrl);
      frameBlobUrlsRef.current.delete(key);
    }
    lastFrameSigRef.current.delete(key);
  }, []);

  useEffect(() => {
    const timers = toastTimersRef.current;
    const blobUrls = frameBlobUrlsRef.current;
    const abortControllers = frameAbortControllersRef.current;
    const frameSigs = lastFrameSigRef.current;
    return () => {
      timers.forEach((timer) => window.clearTimeout(timer));
      timers.clear();
      abortControllers.forEach((ctrl) => ctrl.abort());
      abortControllers.clear();
      blobUrls.forEach((url) => URL.revokeObjectURL(url));
      blobUrls.clear();
      frameSigs.clear();
    };
  }, []);

  const lastFrameRequest = useRef(new Map<string, number>());
  const fetchFrame = useCallback(
    async (cameraId: string, force = false) => {
      if (!getAuthToken()) return;
      const key = cameraId.toLowerCase();
      if (inFlightFramesRef.current.has(key)) return;
      const backoffUntil = frameBackoffUntilRef.current.get(key) ?? 0;
      if (!force && Date.now() < backoffUntil) return;
      const now = Date.now();
      // Frame broadcasts already trigger reads. Poll only as a fallback.
      const interval = force ? 250 : wsStateRef.current === 'OPEN' ? 3000 : FRAME_POLL_INTERVAL_MS;
      if (now - (lastFrameRequest.current.get(key) ?? 0) < interval) return;
      lastFrameRequest.current.set(key, now);
      inFlightFramesRef.current.add(key);

      const controller = new AbortController();
      frameAbortControllersRef.current.set(key, controller);

      try {
        const frame = await apiService.fetchCameraFrameBlob(cameraId, {
          timeoutMs: FRAME_REQUEST_TIMEOUT_MS,
          signal: controller.signal,
        });
        if (!frame.ok) {
          if (frame.status === 404 || frame.status === 401 || frame.status === 403) {
            frameBackoffUntilRef.current.set(key, Date.now() + FRAME_404_BACKOFF_MS);
          }
          if (frame.status === 404) {
            revokeCameraBlob(cameraId);
            setCameras((prev) =>
              prev.map((cam) =>
                cam.camera_id === cameraId || cam.camera_id.toLowerCase() === key
                  ? {
                      ...cam,
                      thumbnail_url: cam.thumbnail_url.startsWith('blob:') ? '' : cam.thumbnail_url,
                      last_frame_at: null,
                      frame_error: 'NO SIGNAL',
                    }
                  : cam
              )
            );
          } else {
            setCameras((prev) =>
              prev.map((cam) =>
                cam.camera_id === cameraId || cam.camera_id.toLowerCase() === key
                  ? { ...cam, frame_error: frame.error }
                  : cam
              )
            );
          }
          return;
        }

        frameBackoffUntilRef.current.delete(key);
        const hasHeaderSig = Boolean(frame.evidenceSha256 || frame.timestamp);
        const nextSig = `${frame.evidenceSha256 ?? ''}|${frame.timestamp ?? ''}`;
        const prevSig = lastFrameSigRef.current.get(key);

        // If backend serves the identical cached frame headers, do not refresh last_frame_at
        // so the 1s freshness evaluator can detect a stopped/frozen stream.
        if (hasHeaderSig && prevSig === nextSig && frameBlobUrlsRef.current.has(key)) {
          URL.revokeObjectURL(frame.objectUrl);
          return;
        }

        lastFrameSigRef.current.set(key, nextSig);
        const prevUrl = frameBlobUrlsRef.current.get(key);
        if (prevUrl && prevUrl !== frame.objectUrl) {
          URL.revokeObjectURL(prevUrl);
        }
        frameBlobUrlsRef.current.set(key, frame.objectUrl);

        const nowIso = new Date().toISOString();
        setCameras((prev) =>
          prev.map((cam) =>
            cam.camera_id === cameraId || cam.camera_id.toLowerCase() === key
              ? {
                  ...cam,
                  stream_status: cam.is_quarantined ? 'quarantined' : 'online',
                  thumbnail_url: frame.objectUrl,
                  last_frame_at: nowIso,
                  frame_error: null,
                  latest_event_time: frame.timestamp || cam.latest_event_time || nowIso,
                  latest_evidence_sha256: frame.evidenceSha256 ?? cam.latest_evidence_sha256,
                  fps: frame.fps ?? cam.fps,
                }
              : cam
          )
        );
      } finally {
        frameAbortControllersRef.current.delete(key);
        inFlightFramesRef.current.delete(key);
      }
    },
    [revokeCameraBlob]
  );

  // Keep authenticated frame downloads from crowding out dashboard reads.
  // Coalesce bursts by camera and keep the latest frame at the head of each feed.
  const pendingFrames = useRef(new Map<string, boolean>());
  const activeFrames = useRef(0);
  const feedsEnabled = useRef(liveFeedsActive);
  useEffect(() => {
    feedsEnabled.current = liveFeedsActive;
    const queue = pendingFrames.current;
    return () => {
      feedsEnabled.current = false;
      queue.clear();
    };
  }, [liveFeedsActive]);

  const refreshCameraFrame = useCallback((id: string, broadcast = false) => {
    const queue = pendingFrames.current;
    queue.set(id, broadcast || Boolean(queue.get(id)));
    const drain = () => {
      if (document.hidden || !feedsEnabled.current) {
        queue.clear();
        return;
      }
      while (activeFrames.current < 4 && queue.size > 0) {
        const [camera, force] = queue.entries().next().value!;
        queue.delete(camera);
        activeFrames.current++;
        void fetchFrame(camera, force).finally(() => {
          activeFrames.current--;
          drain();
        });
      }
    };
    drain();
  }, [fetchFrame]);

  const dismissToast = useCallback((id: string) => {
    const timer = toastTimersRef.current.get(id);
    if (timer) {
      window.clearTimeout(timer);
      toastTimersRef.current.delete(id);
    }
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const addToast = useCallback((alert: Omit<ToastAlert, 'id' | 'timestamp'>) => {
    const id = `toast-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    const newAlert: ToastAlert = {
      ...alert,
      id,
      timestamp: new Date().toLocaleTimeString(),
    };
    setToasts((prev) => [newAlert, ...prev].slice(0, 2));

    const timer = window.setTimeout(() => {
      toastTimersRef.current.delete(id);
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 6000);
    toastTimersRef.current.set(id, timer);
  }, []);

  const upsertEventsFromIncidents = useCallback((incs: IncidentCardData[], cams: CameraCardData[]) => {
    const derivedEvents: TimelineEvent[] = incs.slice(0, 50).map((inc) => {
      const cam = cams.find((c) => c.camera_id === inc.camera_id);
      const scoreText = inc.threat_score !== null ? `Threat: ${inc.threat_score}` : 'Threat: Pending AI';
      return {
        event_id: inc.event_id || inc.incident_id,
        incident_id: inc.incident_id,
        camera_id: inc.camera_id,
        camera_name: cam?.camera_name || inc.camera_id,
        location_name: inc.location_name,
        event_type: inc.event_type || inc.reason_codes[0] || 'security_event',
        timestamp: inc.timestamp_start,
        severity: inc.severity,
        description: `${inc.title} (${scoreText}, Conf: ${Math.round(inc.confidence * 100)}%)`,
      };
    });

    setEvents((prev) => {
      const byId = new Map<string, TimelineEvent>();
      for (const item of [...derivedEvents, ...prev]) {
        const key = item.event_id || item.incident_id || `${item.camera_id}-${item.timestamp}`;
        if (!byId.has(key)) {
          byId.set(key, item);
        }
      }
      return Array.from(byId.values())
        .sort((a, b) => new Date(b.timestamp).getTime() - new Date(a.timestamp).getTime())
        .slice(0, 50);
    });
  }, []);

  const markIncidentHighlighted = useCallback((incidentId: string) => {
    setNewlyReceivedIds((prev) => {
      const next = new Set(prev);
      next.add(incidentId);
      return next;
    });
    window.setTimeout(() => {
      setNewlyReceivedIds((prev) => {
        if (!prev.has(incidentId)) return prev;
        const next = new Set(prev);
        next.delete(incidentId);
        return next;
      });
    }, 4000);
  }, []);

  // Changing views only changes frame polling; it must not reload the whole dashboard.
  const syncVersion = useRef(0);
  const syncAllData = useCallback(
    async (showInitialLoader: boolean) => {
      const version = ++syncVersion.current;
      if (showInitialLoader) setIsLoading(true);
      else setIsSyncing(true);
      try {
        // Start independent reads together. Only camera fallback needs the incidents.
        const incidentsRequest = apiService.fetchIncidents();
        const camerasRequest = apiService.fetchCameras(incidentsRequest.then(data => data.incidents));
        const auditRequest = apiService.fetchAuditLogs();
        const healthRequest = apiService.fetchHealth(
          camerasRef.current.filter(c => c.stream_status === 'online').length,
          camerasRef.current.length,
          0
        );
        const incResult = await incidentsRequest;
        if (version !== syncVersion.current) return;
        setIncidents(incResult.incidents);
        setIncidentsError(incResult.error);
        setAuthRequired(incResult.authRequired);

        // If backend incidents API responded cleanly, mark workspace as synced
        if (!incResult.error) {
          setLastSyncedAt(new Date().toISOString());
        }

        // Keep selectedIncident in sync without interrupting operator
        setSelectedIncident((curr) => {
          if (!curr) return curr;
          const updated = incResult.incidents.find((i) => i.incident_id === curr.incident_id);
          return updated || curr;
        });

        const camResult = await camerasRequest;
        if (version !== syncVersion.current) return;
        setCameras(camResult.cameras);
        setCamerasSource(camResult.source);

        if (feedsEnabled.current && !document.hidden) {
          for (const cam of camResult.cameras) {
            if (cam.stream_status === 'online' && !cam.is_quarantined) refreshCameraFrame(cam.camera_id);
          }
        }

        upsertEventsFromIncidents(incResult.incidents, camResult.cameras);

        setIsLoading(false);
        const [auditResult, initialHealth] = await Promise.all([auditRequest, healthRequest]);
        if (version !== syncVersion.current) return;
        setAuditLogs(auditResult.logs);
        setAuditLogsAvailable(auditResult.available);
        setAuditLogsError(auditResult.error);
        const activeCams = camResult.cameras.filter((c) => c.stream_status === 'online').length;
        const openIncs = incResult.incidents.filter((i) => i.status === 'open').length;
        setHealth((prev) => {
          const resolvedStatus =
            initialHealth.status === 'disconnected' && !incResult.error
              ? 'healthy'
              : initialHealth.status === 'disconnected' &&
                wsStateRef.current === 'OPEN' &&
                prev?.status === 'healthy'
              ? 'healthy'
              : initialHealth.status;
          return {
            ...initialHealth,
            active_cameras_count: activeCams,
            total_cameras_count: camResult.cameras.length,
            open_incidents_count: openIncs,
            status: resolvedStatus,
          };
        });
      } finally {
        if (version === syncVersion.current) {
          setIsLoading(false);
          setIsSyncing(false);
        }
      }
    },
    [upsertEventsFromIncidents, refreshCameraFrame]
  );

  const refreshData = useCallback(async () => {
    await syncAllData(camerasRef.current.length === 0 && incidents.length === 0);
  }, [syncAllData, incidents.length]);

  useEffect(() => {
    const onOnline = () => setIsOnline(true);
    const onOffline = () => setIsOnline(false);
    window.addEventListener('online', onOnline);
    window.addEventListener('offline', onOffline);
    return () => {
      window.removeEventListener('online', onOnline);
      window.removeEventListener('offline', onOffline);
    };
  }, []);

  useEffect(() => {
    wsService.syncAuthToken();
    void syncAllData(true);
    const healthInterval = window.setInterval(() => {
      if (typeof document !== 'undefined' && document.hidden) return;
      const activeCams = camerasRef.current.filter((c) => c.stream_status === 'online').length;
      apiService
        .fetchHealth(activeCams, camerasRef.current.length, 0)
        .then((h) => {
          setHealth((prev) => {
            // Avoid flipping to disconnected on a single transient probe failure while WS is OPEN
            if (h.status === 'disconnected' && wsStateRef.current === 'OPEN' && prev?.status === 'healthy') {
              return prev;
            }
            return h;
          });
          if (h.status !== 'disconnected') {
            setLastSyncedAt(new Date().toISOString());
          }
        });
    }, 30000);
    return () => {
      syncVersion.current++;
      window.clearInterval(healthInterval);
    };
  }, [syncAllData]);

  // Check for missed frame updates only when Live Cameras or Camera Management is visible
  useEffect(() => {
    if (APP_CONFIG.demoMode || !liveFeedsActive) return;
    const frameInterval = window.setInterval(() => {
      if (typeof document !== 'undefined' && document.hidden) return;
      const onlineCams = camerasRef.current.filter(
        (c) =>
          c.stream_status === 'online' &&
          !c.is_quarantined &&
          c.camera_id.toUpperCase() !== 'CAM-MOBILE-01'
      );
      for (const cam of onlineCams) {
        void refreshCameraFrame(cam.camera_id);
      }
    }, FRAME_POLL_INTERVAL_MS);
    return () => window.clearInterval(frameInterval);
  }, [refreshCameraFrame, liveFeedsActive]);

  // 1s freshness evaluator: revoke stale/stopped blob URLs so frozen frames never stay locked
  useEffect(() => {
    if (APP_CONFIG.demoMode) return;
    const evaluator = window.setInterval(() => {
      const now = Date.now();
      const wsDisconnected = wsStateRef.current === 'CLOSED';
      const staleIds: Array<{ id: string; reason: string }> = [];

      for (const cam of camerasRef.current) {
        const hasBlobOrFrame =
          cam.thumbnail_url.startsWith('blob:') || Boolean(cam.last_frame_at);
        if (!hasBlobOrFrame) continue;

        const isStopped =
          cam.stream_status === 'offline' || cam.stream_status === 'quarantined';
        const ageMs = cam.last_frame_at
          ? Math.max(0, now - new Date(cam.last_frame_at).getTime())
          : Infinity;
        const isStale = ageMs > FRAME_STALE_THRESHOLD_MS;

        if (isStopped || isStale || (wsDisconnected && isStale)) {
          staleIds.push({
            id: cam.camera_id,
            reason: isStopped ? 'STREAM STOPPED' : 'NO SIGNAL',
          });
        }
      }

      if (staleIds.length === 0) return;

      for (const { id } of staleIds) {
        const key = id.toLowerCase();
        frameAbortControllersRef.current.get(key)?.abort();
        revokeCameraBlob(id);
      }

      const reasonByKey = new Map(staleIds.map((s) => [s.id.toLowerCase(), s.reason]));
      setCameras((prev) =>
        prev.map((cam) => {
          const reason = reasonByKey.get(cam.camera_id.toLowerCase());
          if (!reason) return cam;
          return {
            ...cam,
            thumbnail_url: cam.thumbnail_url.startsWith('blob:') ? '' : cam.thumbnail_url,
            last_frame_at: null,
            frame_error: reason,
          };
        })
      );
    }, 1000);
    return () => window.clearInterval(evaluator);
  }, [revokeCameraBlob]);

  // Handle incoming real-time WebSocket messages with event_id/id deduplication
  useEffect(() => {
    const unsubState = wsService.onStateChange((state) => {
      setWsState(state);
      setIsMockMode(wsService.isMockMode());
    });

    const unsubLatency = wsService.onLatencyChange((ms) => {
      setWsLatencyMs(ms);
    });

    const unsubReconnect = wsService.onReconnect(() => {
      void syncAllData(false);
    });

    const unsubMsg = wsService.onMessage((msg: WebSocketMessage) => {
      setLastSyncedAt(new Date().toISOString());
      if (msg.message_type === 'camera.status') {
        const payload = msg.payload as Partial<CameraCardData> & { camera_id: string };
        if (!payload.camera_id) return;
        setCameras((prev) => {
          const exists = prev.some((c) => c.camera_id === payload.camera_id);
          if (!exists) {
            return [
              ...prev,
              {
                camera_id: payload.camera_id,
                camera_name: payload.camera_name || `Camera ${payload.camera_id}`,
                location_name: payload.location_name || payload.zone_id || 'Monitored Zone',
                zone_id: payload.zone_id,
                stream_status: payload.stream_status || 'online',
                fps: payload.fps ?? null,
                resolution_width: payload.resolution_width ?? null,
                resolution_height: payload.resolution_height ?? null,
                active_track_count: payload.active_track_count ?? 0,
                latest_event_type: payload.latest_event_type || 'telemetry',
                latest_event_time: payload.latest_event_time || msg.timestamp,
                thumbnail_url: payload.thumbnail_url || '',
                stream_url: payload.stream_url || '',
              },
            ];
          }
          return prev.map((cam) =>
            cam.camera_id === payload.camera_id ? { ...cam, ...payload } : cam
          );
        });
      } else if (msg.message_type === 'frame.update') {
        const p = msg.payload as {
          camera_id: string;
          timestamp?: string;
          evidence_sha256?: string;
          fps?: number | null;
        };
        if (p.camera_id) {
          setCameras((prev) => {
            const exists = prev.some(
              (c) => c.camera_id === p.camera_id || c.camera_id.toLowerCase() === p.camera_id.toLowerCase()
            );
            if (exists) return prev;
            return [
              ...prev,
              {
                camera_id: p.camera_id,
                camera_name: `Camera ${p.camera_id}`,
                location_name: 'Monitored Zone',
                stream_status: 'online',
                fps: p.fps ?? null,
                resolution_width: null,
                resolution_height: null,
                active_track_count: 0,
                latest_event_type: 'live_stream',
                latest_event_time: p.timestamp || msg.timestamp,
                latest_evidence_sha256: p.evidence_sha256 ?? null,
                thumbnail_url: '',
                stream_url: '',
              },
            ];
          });
          if (feedsEnabled.current && !document.hidden) {
            void refreshCameraFrame(p.camera_id, true);
          }
        }
      } else if (msg.message_type === 'event.created') {
        const p = msg.payload as {
          event_id?: string;
          id?: string;
          camera_id: string;
          event_type: string;
          zone_id?: string;
          threat_score?: number | null;
          severity?: IncidentSeverity;
          evidence_uri?: string;
          evidence_sha256?: string;
          metadata?: Record<string, unknown>;
        };
        const eventKey = p.event_id || p.id;
        if (!eventKey) return;

        const matchingCam = camerasRef.current.find((c) => c.camera_id === p.camera_id);
        const sev: IncidentSeverity = p.severity || 'medium';
        const scoreLabel =
          typeof p.threat_score === 'number' ? `Threat: ${p.threat_score}` : 'Threat: Pending';
        const cleanType = normalizeEventType(p.event_type);

        const newEvent: TimelineEvent = {
          event_id: eventKey,
          camera_id: p.camera_id,
          camera_name: matchingCam ? matchingCam.camera_name : p.camera_id,
          location_name: matchingCam ? matchingCam.location_name : p.zone_id || 'Monitored Perimeter',
          event_type: cleanType,
          timestamp: msg.timestamp,
          severity: sev,
          description: `Live Alert: ${cleanType.replace(/_/g, ' ')} detected (${scoreLabel})`,
        };

        setEvents((prev) => {
          if (prev.some((e) => e.event_id === newEvent.event_id)) {
            return prev;
          }
          return [newEvent, ...prev].slice(0, 50);
        });

        const snapshot = extractSnapshotPreview(p.evidence_uri, p.metadata);
        setCameras((prev) =>
          prev.map((cam) =>
            cam.camera_id === p.camera_id
              ? {
                  ...cam,
                  latest_event_type: cleanType,
                  latest_event_time: msg.timestamp,
                  latest_event_id: eventKey,
                  latest_evidence_sha256: p.evidence_sha256 ?? cam.latest_evidence_sha256,
                  thumbnail_url: snapshot || cam.thumbnail_url,
                  active_track_count: cam.active_track_count + 1,
                }
              : cam
          )
        );

        if (sev === 'critical' || sev === 'high') {
          addToast({
            title: `Alert: ${cleanType.toUpperCase()}`,
            message: `${matchingCam?.camera_name || p.camera_id} (${scoreLabel})`,
            severity: sev,
          });
        }
      } else if (msg.message_type === 'incident.created' || msg.message_type === 'incident.updated') {
        const raw = msg.payload as BackendIncidentOut;
        const inc = mapBackendIncident(raw);

        setIncidents((prev) => deduplicateIncidents([inc, ...prev]));
        setSelectedIncident((curr) =>
          curr && curr.incident_id === inc.incident_id ? inc : curr
        );

        const snapshot = extractSnapshotPreview(inc.evidence_uri, inc.metadata);
        setCameras((prev) =>
          prev.map((cam) =>
            cam.camera_id === inc.camera_id
              ? {
                  ...cam,
                  latest_event_type: inc.event_type,
                  latest_event_time: inc.timestamp_start,
                  latest_event_id: inc.event_id,
                  latest_evidence_sha256: inc.evidence_sha256 ?? cam.latest_evidence_sha256,
                  thumbnail_url: snapshot || cam.thumbnail_url,
                }
              : cam
          )
        );

        if (msg.message_type === 'incident.created') {
          markIncidentHighlighted(inc.incident_id);
          addToast({
            title: `New ${inc.severity} incident`,
            message: inc.title,
            severity: inc.severity,
          });
        }
      }
    });

    return () => {
      unsubState();
      unsubLatency();
      unsubReconnect();
      unsubMsg();
    };
  }, [addToast, refreshCameraFrame, syncAllData, markIncidentHighlighted]);

  const toggleMockMode = useCallback(() => {
    if (!APP_CONFIG.demoMode) return;
    const next = !isMockMode;
    wsService.setMockMode(next);
    setIsMockMode(next);
  }, [isMockMode]);

  const reconnectWebSocket = useCallback(() => {
    wsService.reconnectNow();
  }, []);

  const acknowledgeIncident = useCallback(
    async (incidentId: string) => {
      const target = incidents.find((i) => i.incident_id === incidentId);
      if (!target) return;

      const result = await apiService.acknowledgeEvent(target.event_id || target.incident_id);
      if (!result.ok) {
        addToast({
          title: 'Acknowledge Not Persisted',
          message: result.message,
          severity: 'high',
        });
        return;
      }

      setIncidents((prev) =>
        prev.map((inc) =>
          inc.incident_id === incidentId ? { ...inc, status: 'acknowledged' } : inc
        )
      );
      setSelectedIncident((curr) =>
        curr && curr.incident_id === incidentId ? { ...curr, status: 'acknowledged' } : curr
      );
      addToast({
        title: 'Incident acknowledged',
        message: `${target.title} marked as acknowledged.`,
        severity: 'low',
      });
    },
    [incidents, addToast]
  );

  const updateIncidentStatus = useCallback(
    async (incidentId: string, status: IncidentStatus) => {
      const result = await apiService.updateIncidentStatus(incidentId, status);
      if (!result.ok) {
        addToast({
          title: 'Status Update Not Persisted',
          message: result.message,
          severity: 'high',
        });
        return;
      }
      setIncidents((prev) =>
        prev.map((inc) => (inc.incident_id === incidentId ? { ...inc, status } : inc))
      );
      setSelectedIncident((curr) =>
        curr && curr.incident_id === incidentId ? { ...curr, status } : curr
      );
    },
    [addToast]
  );

  const quarantineCamera = useCallback(
    async (cameraId: string, reason: string): Promise<boolean> => {
      const result = await apiService.quarantineCamera(cameraId, reason);
      if (!result.ok) {
        addToast({
          title: `Quarantine Failed (${cameraId})`,
          message: result.error || 'Unknown error',
          severity: 'high',
        });
        return false;
      }

      setCameras((prev) =>
        prev.map((cam) =>
          cam.camera_id === cameraId
            ? {
                ...cam,
                stream_status: 'quarantined',
                is_quarantined: true,
                quarantine_record: result.data
                  ? {
                      id: `q-${Date.now()}`,
                      camera_id: result.data.camera_id,
                      reason: result.data.reason,
                      quarantined_by: result.data.quarantined_by,
                      status: result.data.status,
                      created_at: result.data.timestamp,
                    }
                  : cam.quarantine_record,
              }
            : cam
        )
      );
      addToast({
        title: `Camera Quarantined: ${cameraId}`,
        message: `Network hook: ${result.data?.network_hook_status || 'isolated'}`,
        severity: 'medium',
      });
      return true;
    },
    [addToast]
  );

  const releaseCameraQuarantine = useCallback(
    async (cameraId: string): Promise<boolean> => {
      const result = await apiService.releaseCameraQuarantine(cameraId);
      if (!result.ok) {
        addToast({
          title: `Release Failed (${cameraId})`,
          message: result.error || 'Unknown error',
          severity: 'high',
        });
        return false;
      }

      setCameras((prev) =>
        prev.map((cam) =>
          cam.camera_id === cameraId
            ? { ...cam, stream_status: 'online', is_quarantined: false, quarantine_record: null }
            : cam
        )
      );
      addToast({
        title: `Camera Released: ${cameraId}`,
        message: 'Quarantine lifted',
        severity: 'low',
      });
      return true;
    },
    [addToast]
  );

  const threatSummary: ThreatSummaryData = useMemo(() => {
    const total = incidents.length;
    const scored = incidents.filter((i): i is IncidentCardData & { threat_score: number } =>
      typeof i.threat_score === 'number'
    );
    const avgScore = scored.length
      ? Math.round(scored.reduce((sum, i) => sum + i.threat_score, 0) / scored.length)
      : 0;
    const crit = incidents.filter((i) => i.severity === 'critical').length;
    const high = incidents.filter((i) => i.severity === 'high').length;
    const activeTracks = cameras.reduce((sum, c) => sum + (c.active_track_count || 0), 0);

    let level: ThreatSummaryData['threat_level'] = 'DEFCON-4 (Normal)';
    if (crit > 0 || avgScore > 75) level = 'DEFCON-1 (Critical Breach)';
    else if (high > 1 || avgScore > 60) level = 'DEFCON-2 (High Alert)';
    else if (high === 1 || avgScore > 40) level = 'DEFCON-3 (Elevated)';

    return {
      total_incidents: total,
      average_threat_score: avgScore,
      critical_alerts_count: crit,
      high_alerts_count: high,
      active_tracks: activeTracks,
      threat_level: level,
    };
  }, [incidents, cameras]);

  const [isStale, setIsStale] = useState<boolean>(false);

  const syncStatus: SyncConnectionStatus = useMemo(() => {
    if (!isOnline) return 'offline';
    if (isSyncing) return 'synchronising';
    if (wsState === 'CONNECTING') return 'reconnecting';
    if (wsState === 'OPEN' || wsState === 'MOCK_STREAM') {
      if (health?.status === 'disconnected') return 'interrupted';
      return 'connected';
    }
    return 'interrupted';
  }, [isOnline, isSyncing, wsState, health?.status]);

  // Only mark displayed data as stale if offline or disconnected for > 12 seconds
  useEffect(() => {
    if (!isOnline || health?.status === 'disconnected') {
      setIsStale(true);
      return;
    }
    if (syncStatus === 'connected' || syncStatus === 'synchronising') {
      setIsStale(false);
      return;
    }
    const timer = window.setTimeout(() => {
      setIsStale(true);
    }, 12000);
    return () => window.clearTimeout(timer);
  }, [isOnline, health?.status, syncStatus]);

  return (
    <CommandCenterContext.Provider
      value={{
        cameras,
        camerasSource,
        incidents,
        incidentsError,
        authRequired,
        isLoading,
        events,
        auditLogs,
        auditLogsAvailable,
        auditLogsError,
        health,
        selectedIncident,
        selectedCamera,
        toasts,
        wsState,
        syncStatus,
        isSyncing,
        lastSyncedAt,
        wsLatencyMs,
        isOnline,
        isStale,
        newlyReceivedIds,
        liveFeedsActive,
        setLiveFeedsActive,
        isMockMode,
        threatSummary,
        filterSeverity,
        filterStatus,
        mediamtxConfig,
        updateMediaMtxConfig,
        setSelectedIncident,
        setSelectedCamera,
        setFilterSeverity,
        setFilterStatus,
        acknowledgeIncident,
        updateIncidentStatus,
        quarantineCamera,
        releaseCameraQuarantine,
        dismissToast,
        toggleMockMode,
        reconnectWebSocket,
        refreshData,
      }}
    >
      {children}
    </CommandCenterContext.Provider>
  );
};

export const useCommandCenter = (): CommandCenterContextType => {
  const ctx = useContext(CommandCenterContext);
  if (!ctx) {
    throw new Error('useCommandCenter must be used within CommandCenterProvider');
  }
  return ctx;
};
