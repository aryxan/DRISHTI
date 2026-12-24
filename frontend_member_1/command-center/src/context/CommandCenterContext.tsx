import React, { createContext, useContext, useState, useEffect, useCallback, useMemo, useRef } from 'react';
import { APP_CONFIG } from '../config/env';
import type { CameraCardData } from '../types/camera';
import type { IncidentCardData, IncidentSeverity, IncidentStatus, ThreatSummaryData } from '../types/incident';
import type { SystemHealthData, WSConnectionState, WebSocketMessage } from '../types/websocket';
import {
  apiService,
  extractSnapshotPreview,
  mapBackendIncident,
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
  health: SystemHealthData | null;
  selectedIncident: IncidentCardData | null;
  selectedCamera: CameraCardData | null;
  toasts: ToastAlert[];
  wsState: WSConnectionState;
  isMockMode: boolean;
  threatSummary: ThreatSummaryData;
  filterSeverity: IncidentSeverity | 'ALL';
  filterStatus: IncidentStatus | 'ALL';
  setSelectedIncident: (inc: IncidentCardData | null) => void;
  setSelectedCamera: (cam: CameraCardData | null) => void;
  setFilterSeverity: (sev: IncidentSeverity | 'ALL') => void;
  setFilterStatus: (st: IncidentStatus | 'ALL') => void;
  acknowledgeIncident: (incidentId: string) => Promise<void>;
  updateIncidentStatus: (incidentId: string, status: IncidentStatus) => Promise<void>;
  quarantineCamera: (cameraId: string, reason: string) => Promise<boolean>;
  dismissToast: (id: string) => void;
  toggleMockMode: () => void;
  reconnectWebSocket: () => void;
  refreshData: () => Promise<void>;
}

const CommandCenterContext = createContext<CommandCenterContextType | undefined>(undefined);

export const CommandCenterProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [cameras, setCameras] = useState<CameraCardData[]>([]);
  const [camerasSource, setCamerasSource] = useState<'backend' | 'derived' | 'demo'>('derived');
  const [incidents, setIncidents] = useState<IncidentCardData[]>([]);
  const [incidentsError, setIncidentsError] = useState<string | null>(null);
  const [authRequired, setAuthRequired] = useState<boolean>(false);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [events, setEvents] = useState<TimelineEvent[]>([]);
  const [health, setHealth] = useState<SystemHealthData | null>(null);
  const [selectedIncident, setSelectedIncident] = useState<IncidentCardData | null>(null);
  const [selectedCamera, setSelectedCamera] = useState<CameraCardData | null>(null);
  const [toasts, setToasts] = useState<ToastAlert[]>([]);
  const [wsState, setWsState] = useState<WSConnectionState>(wsService.getState());
  const [isMockMode, setIsMockMode] = useState<boolean>(wsService.isMockMode());
  const [filterSeverity, setFilterSeverity] = useState<IncidentSeverity | 'ALL'>('ALL');
  const [filterStatus, setFilterStatus] = useState<IncidentStatus | 'ALL'>('ALL');

  const toastTimersRef = useRef<Map<string, number>>(new Map());
  const camerasRef = useRef<CameraCardData[]>([]);
  camerasRef.current = cameras;

  useEffect(() => {
    const timers = toastTimersRef.current;
    return () => {
      timers.forEach((timer) => window.clearTimeout(timer));
      timers.clear();
    };
  }, []);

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
      return {
        event_id: inc.event_id || inc.incident_id,
        incident_id: inc.incident_id,
        camera_id: inc.camera_id,
        camera_name: cam?.camera_name || inc.camera_id,
        location_name: inc.location_name,
        event_type: inc.reason_codes[0] || inc.title,
        timestamp: inc.timestamp_start,
        severity: inc.severity,
        description: `${inc.title} (Threat: ${inc.threat_score}, Conf: ${Math.round(inc.confidence * 100)}%)`,
      };
    });

    setEvents((prev) => {
      const byId = new Map<string, TimelineEvent>();
      for (const item of [...derivedEvents, ...prev]) {
        const key = item.event_id || `${item.camera_id}-${item.timestamp}`;
        if (!byId.has(key)) {
          byId.set(key, item);
        }
      }
      return Array.from(byId.values())
        .sort((a, b) => new Date(b.timestamp).getTime() - new Date(a.timestamp).getTime())
        .slice(0, 50);
    });
  }, []);

  const refreshData = useCallback(async () => {
    setIsLoading(true);
    try {
      const incResult = await apiService.fetchIncidents();
      setIncidents(incResult.incidents);
      setIncidentsError(incResult.error);
      setAuthRequired(incResult.authRequired);

      const camResult = await apiService.fetchCameras(incResult.incidents);
      setCameras(camResult.cameras);
      setCamerasSource(camResult.source);

      upsertEventsFromIncidents(incResult.incidents, camResult.cameras);

      const activeCams = camResult.cameras.filter((c) => c.stream_status === 'online').length;
      const openIncs = incResult.incidents.filter((i) => i.status === 'open').length;
      const healthData = await apiService.fetchHealth(
        activeCams,
        camResult.cameras.length,
        openIncs
      );
      setHealth(healthData);
    } finally {
      setIsLoading(false);
    }
  }, [upsertEventsFromIncidents]);

  useEffect(() => {
    refreshData();
    const healthInterval = window.setInterval(() => {
      const activeCams = camerasRef.current.filter((c) => c.stream_status === 'online').length;
      apiService
        .fetchHealth(activeCams, camerasRef.current.length, 0)
        .then((h) => setHealth(h));
    }, 30000);
    return () => window.clearInterval(healthInterval);
  }, [refreshData]);

  // Handle incoming real-time WebSocket messages with deduplication
  useEffect(() => {
    const unsubState = wsService.onStateChange((state) => {
      setWsState(state);
      setIsMockMode(wsService.isMockMode());
    });

    const unsubMsg = wsService.onMessage((msg: WebSocketMessage) => {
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
      } else if (msg.message_type === 'event.created') {
        const p = msg.payload as {
          event_id: string;
          camera_id: string;
          event_type: string;
          zone_id?: string;
          threat_score?: number;
          severity?: IncidentSeverity;
          evidence_uri?: string;
          metadata?: Record<string, unknown>;
        };
        const matchingCam = camerasRef.current.find((c) => c.camera_id === p.camera_id);
        const sev: IncidentSeverity = p.severity || 'medium';
        const score = p.threat_score ?? 50;

        const newEvent: TimelineEvent = {
          event_id: p.event_id,
          camera_id: p.camera_id,
          camera_name: matchingCam ? matchingCam.camera_name : p.camera_id,
          location_name: matchingCam ? matchingCam.location_name : p.zone_id || 'Monitored Perimeter',
          event_type: p.event_type,
          timestamp: msg.timestamp,
          severity: sev,
          description: `Live Alert: ${(p.event_type || 'event').replace('_', ' ')} detected (Threat: ${score})`,
        };

        setEvents((prev) => {
          if (prev.some((e) => e.event_id === newEvent.event_id)) {
            return prev;
          }
          return [newEvent, ...prev].slice(0, 50);
        });

        // Update camera latest event & snapshot if provided
        const snapshot = extractSnapshotPreview(p.evidence_uri, p.metadata);
        setCameras((prev) =>
          prev.map((cam) =>
            cam.camera_id === p.camera_id
              ? {
                  ...cam,
                  latest_event_type: p.event_type,
                  latest_event_time: msg.timestamp,
                  thumbnail_url: snapshot || cam.thumbnail_url,
                  active_track_count: cam.active_track_count + 1,
                }
              : cam
          )
        );

        if (sev === 'critical' || sev === 'high') {
          addToast({
            title: `Alert: ${p.event_type.toUpperCase()}`,
            message: `${matchingCam?.camera_name || p.camera_id} reported threat level ${score}`,
            severity: sev,
          });
        }
      } else if (msg.message_type === 'incident.created' || msg.message_type === 'incident.updated') {
        const raw = msg.payload as BackendIncidentOut;
        const inc = mapBackendIncident(raw);

        setIncidents((prev) => {
          const existingIdx = prev.findIndex(
            (x) => x.incident_id === inc.incident_id || (inc.event_id && x.event_id === inc.event_id)
          );
          if (existingIdx >= 0) {
            const copy = [...prev];
            copy[existingIdx] = { ...copy[existingIdx], ...inc };
            return copy;
          }
          return [inc, ...prev];
        });

        if (msg.message_type === 'incident.created') {
          addToast({
            title: `NEW INCIDENT: ${inc.severity.toUpperCase()}`,
            message: inc.title,
            severity: inc.severity,
          });
        }
      }
    });

    return () => {
      unsubState();
      unsubMsg();
    };
  }, [addToast]);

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
      addToast({
        title: 'Incident Acknowledged',
        message: `Incident ${incidentId} acknowledged`,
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
            ? { ...cam, stream_status: 'quarantined', is_quarantined: true }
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

  const threatSummary: ThreatSummaryData = useMemo(() => {
    const total = incidents.length;
    const avgScore = total
      ? Math.round(incidents.reduce((sum, i) => sum + i.threat_score, 0) / total)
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
        health,
        selectedIncident,
        selectedCamera,
        toasts,
        wsState,
        isMockMode,
        threatSummary,
        filterSeverity,
        filterStatus,
        setSelectedIncident,
        setSelectedCamera,
        setFilterSeverity,
        setFilterStatus,
        acknowledgeIncident,
        updateIncidentStatus,
        quarantineCamera,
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
