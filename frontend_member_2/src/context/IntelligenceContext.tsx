import React, { createContext, useContext, useState, useEffect, useCallback, useMemo, useRef } from 'react';
import { Incident, IncidentFilterOptions, IncidentStatus } from '../types/incident';
import { AISummary, AISummaryByIncident, Citation } from '../types/ai';
import { OSINTContextByIncident } from '../types/osint';
import { TrackTrajectory } from '../types/track';
import { TimelineEvent } from '../types/timeline';
import { WebSocketMessage, WebSocketMessageType, WSConnectionState, SystemHealthData } from '../types/websocket';

import { APP_CONFIG } from '../config/env';
import {
  apiService,
  BackendIncidentOut,
  buildAISummaryFromIncident,
  mapBackendIncident,
} from '../services/api';
import { buildDynamicOSINTFromIncident } from '../fixtures/mockOSINT';
import { wsService } from '../services/websocket';

import { mockTracksByIncident } from '../fixtures/mockTracks';
import { mockTimelineEventsByIncident } from '../fixtures/mockTimeline';

interface IntelligenceContextType {
  incidents: Incident[];
  selectedIncident: Incident | null;
  selectedIncidentId: string | null;
  aiSummaryByIncident: AISummaryByIncident;
  osintContextByIncident: OSINTContextByIncident;
  tracksByIncident: Record<string, TrackTrajectory[]>;
  timelineByIncident: Record<string, TimelineEvent[]>;
  
  filters: IncidentFilterOptions;
  setFilter: (updater: Partial<IncidentFilterOptions>) => void;
  resetFilters: () => void;
  filteredIncidents: Incident[];
  isFilterOpen: boolean;
  toggleFilterOpen: () => void;

  isLoading: boolean;
  isDetailLoading: boolean;
  error: string | null;
  isStale: boolean;
  staleReason: string | null;
  
  wsConnectionState: WSConnectionState;
  isMockMode: boolean;
  health: SystemHealthData | null;
  toggleMockMode: (enabled: boolean) => void;
  reconnectAndRefresh: () => Promise<void>;

  selectIncident: (id: string) => void;
  updateIncidentStatus: (id: string, status: IncidentStatus) => Promise<void>;
  refreshAnalysis: (id: string) => Promise<void>;
  
  activeCitation: Citation | null;
  openCitation: (citation: Citation) => void;
  closeCitation: () => void;

  toastMessage: { text: string; type: 'info' | 'success' | 'warning' } | null;
  dismissToast: () => void;
  simulateWSMessage: (type: WebSocketMessageType) => void;
}

const defaultFilters: IncidentFilterOptions = {
  searchQuery: '',
  severities: [],
  statuses: [],
  camera_id: '',
  minThreatScore: 0,
  selectedReasonCode: null,
};

const IntelligenceContext = createContext<IntelligenceContextType | undefined>(undefined);

export const IntelligenceProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [selectedIncidentId, setSelectedIncidentId] = useState<string | null>(null);
  
  const [aiSummaryByIncident, setAiSummaryByIncident] = useState<AISummaryByIncident>({});
  const [osintContextByIncident, setOsintContextByIncident] = useState<OSINTContextByIncident>({});
  const [tracksByIncident] = useState<Record<string, TrackTrajectory[]>>(APP_CONFIG.demoMode ? mockTracksByIncident : {});
  const [timelineByIncident, setTimelineByIncident] = useState<Record<string, TimelineEvent[]>>(APP_CONFIG.demoMode ? mockTimelineEventsByIncident : {});

  const [filters, setFiltersState] = useState<IncidentFilterOptions>(defaultFilters);
  const [isFilterOpen, setIsFilterOpen] = useState<boolean>(false);
  const toggleFilterOpen = useCallback(() => setIsFilterOpen((prev) => !prev), []);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isDetailLoading, setIsDetailLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  
  const [isStale, setIsStale] = useState<boolean>(false);
  const [staleReason, setStaleReason] = useState<string | null>(null);

  const [wsConnectionState, setWsConnectionState] = useState<WSConnectionState>(
    APP_CONFIG.demoMode ? 'SIMULATED' : 'CLOSED'
  );
  const [isMockMode, setIsMockMode] = useState<boolean>(APP_CONFIG.demoMode);
  const [health, setHealth] = useState<SystemHealthData | null>(null);

  const incidentsRef = useRef<Incident[]>(incidents);
  incidentsRef.current = incidents;

  const [activeCitation, setActiveCitation] = useState<Citation | null>(null);
  const [toastMessage, setToastMessage] = useState<{ text: string; type: 'info' | 'success' | 'warning' } | null>(null);

  const setFilter = useCallback((updater: Partial<IncidentFilterOptions>) => {
    setFiltersState((prev) => ({ ...prev, ...updater }));
  }, []);

  const resetFilters = useCallback(() => {
    setFiltersState(defaultFilters);
  }, []);

  const dismissToast = useCallback(() => {
    setToastMessage(null);
  }, []);

  // Only the incident list is required to render the investigation.
  const generation = useRef(0);
  const loadIncidents = useCallback(async () => {
    const current = ++generation.current;
    setIsLoading(true);
    setError(null);
    const healthRequest = apiService.fetchHealth();
    try {
      const data = await apiService.getIncidents();
      if (current !== generation.current) return;
      incidentsRef.current = data;
      setIncidents(data);
      setSelectedIncidentId(previous =>
        data.some(i => i.incident_id === previous) ? previous : data[0]?.incident_id ?? null
      );
      setIsLoading(false);
      void healthRequest.then(healthData => {
        if (current === generation.current) setHealth({
          ...healthData,
          open_incidents_count: data.filter(i => i.status === 'open').length,
        });
      });

      if (!apiService.isMockMode()) {
        const auditLogs = await apiService.fetchAuditLogs(30);
        if (current !== generation.current) return;
        if (auditLogs.length > 0) {
          setTimelineByIncident((prev) => {
            const next = { ...prev };
            for (const log of auditLogs) {
              const incId = log.resource_id;
              if (!incId) continue;
              const existing = next[incId] || [];
              if (existing.some((e) => e.event_id === log.id)) continue;
              const mappedEvt: TimelineEvent = {
                event_id: log.id,
                incident_id: incId,
                timestamp: log.created_at,
                event_type: log.action.includes('status') ? 'status_change' : 'operator_action',
                description: `${log.action} (${log.outcome})`,
                actor: `${log.actor_sub} [${log.actor_role}]`,
                severity: log.outcome === 'denied' ? 'high' : 'info',
              };
              next[incId] = [mappedEvt, ...existing];
            }
            return next;
          });
        }
      }
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : 'Failed to load incidents dataset';
      if (current === generation.current) setError(message);
    } finally {
      if (current === generation.current) setIsLoading(false);
    }
  }, []);

  // Load details for selected incident (AI summary & OSINT context)
  const loadIncidentDetail = useCallback(async (id: string) => {
    setIsDetailLoading(true);
    setIsStale(false);
    setStaleReason(null);
    try {
      const incidentHint = incidentsRef.current.find((i) => i.incident_id === id) || null;
      const [aiData, osintData] = await Promise.all([
        apiService.getAISummary(id, incidentHint),
        apiService.getOSINTContext(id, incidentHint)
      ]);

      if (aiData) {
        setAiSummaryByIncident((prev) => ({ ...prev, [id]: aiData }));
      }
      if (osintData) {
        setOsintContextByIncident((prev) => ({ ...prev, [id]: osintData }));
      }
    } catch (err: unknown) {
      console.error(`Error loading detail for ${id}:`, err);
    } finally {
      setIsDetailLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadIncidents();
    return () => { generation.current++; };
  }, [loadIncidents]);

  useEffect(() => {
    if (selectedIncidentId) {
      loadIncidentDetail(selectedIncidentId);
    }
  }, [selectedIncidentId, loadIncidentDetail]);

  // Handle WebSocket Connection & Message Dispatching
  useEffect(() => {
    const unsubState = wsService.onStateChange((state) => {
      setWsConnectionState(state);
    });

    const unsubMsg = wsService.onMessage('*', (msg: WebSocketMessage) => {


      if (msg.message_type === 'incident.created') {
        const rawPayload = msg.payload as BackendIncidentOut | Incident;
        if (rawPayload && ('incident_id' in rawPayload || 'id' in rawPayload || 'event_id' in rawPayload)) {
          const newInc = mapBackendIncident(rawPayload as BackendIncidentOut);
          setIncidents((prev) => [newInc, ...prev.filter((i) => i.incident_id !== newInc.incident_id)]);
          const derivedSummary = buildAISummaryFromIncident(newInc);
          if (derivedSummary) {
            setAiSummaryByIncident((prev) => ({ ...prev, [newInc.incident_id]: derivedSummary }));
          }
          const derivedOsint = buildDynamicOSINTFromIncident(newInc);
          setOsintContextByIncident((prev) => ({ ...prev, [newInc.incident_id]: derivedOsint }));
          setToastMessage({
            text: `NEW INCIDENT CREATED: ${newInc.title} (${newInc.severity.toUpperCase()})`,
            type: 'warning'
          });
        }
      } else if (msg.message_type === 'incident.updated') {
        const rawPayload = msg.payload as BackendIncidentOut | Incident;
        if (rawPayload && ('incident_id' in rawPayload || 'id' in rawPayload || 'event_id' in rawPayload)) {
          const updatedInc = mapBackendIncident(rawPayload as BackendIncidentOut);
          setIncidents((prev) =>
            prev.map((i) => (i.incident_id === updatedInc.incident_id ? updatedInc : i))
          );
          if (updatedInc.incident_id === selectedIncidentId) {
            setIsStale(true);
            setStaleReason(`Incident status changed to ${updatedInc.status.toUpperCase()}. AI reasoning model should be re-evaluated.`);
          }
          setToastMessage({
            text: `INCIDENT UPDATED: ${updatedInc.incident_id} state changed to ${updatedInc.status.toUpperCase()}`,
            type: 'info'
          });
        }
      } else if (msg.message_type === 'ai.analysis.completed') {
        const payload = msg.payload as { incident_id: string; summary: AISummary };
        if (payload && payload.incident_id && payload.summary) {
          setAiSummaryByIncident((prev) => ({ ...prev, [payload.incident_id]: payload.summary }));
          if (payload.incident_id === selectedIncidentId) {
            setIsStale(false);
            setStaleReason(null);
          }
          setToastMessage({
            text: `AI ANALYSIS COMPLETED for ${payload.incident_id}`,
            type: 'success'
          });
        }
      }
    });

    return () => {
      unsubState();
      unsubMsg();
    };
  }, [selectedIncidentId]);

  const toggleMockMode = useCallback((enabled: boolean) => {
    setIsMockMode(enabled);
    apiService.setMockMode(enabled);
    wsService.setSimulatedMode(enabled);
    void loadIncidents();
  }, [loadIncidents]);

  const reconnectAndRefresh = useCallback(async () => {
    if (!apiService.isMockMode()) {
      wsService.reconnectNow();
    }
    await loadIncidents();
  }, [loadIncidents]);

  const selectIncident = useCallback((id: string) => {
    setSelectedIncidentId(id);
  }, []);

  const updateIncidentStatus = useCallback(async (id: string, status: IncidentStatus) => {
    try {
      const updated = await apiService.updateIncidentStatus(id, status);
      setIncidents((prev) => prev.map((inc) => (inc.incident_id === id ? updated : inc)));
      
      // Dispatch WebSocket update event
      wsService.dispatchMessage({
        message_type: 'incident.updated',
        timestamp: new Date().toISOString(),
        payload: updated
      });

      // Append timeline event
      const newTimelineEvt: TimelineEvent = {
        event_id: `tl-opt-${Date.now()}`,
        incident_id: id,
        timestamp: new Date().toISOString(),
        event_type: 'operator_action',
        description: `Operator changed incident status to ${status.toUpperCase()}`,
        actor: 'Operator-Admin',
        severity: 'info'
      };

      setTimelineByIncident((prev) => ({
        ...prev,
        [id]: [newTimelineEvt, ...(prev[id] || [])]
      }));

    } catch (err: unknown) {
      console.error('Failed to update incident status:', err);
      setToastMessage({ text: 'Failed to update incident status', type: 'warning' });
    }
  }, []);

  const refreshAnalysis = useCallback(async (id: string) => {
    if (!apiService.isMockMode()) {
      await loadIncidents();
      const incident = incidentsRef.current.find(i => i.incident_id === id);
      if (incident) await loadIncidentDetail(id);
      return;
    }
    setIsDetailLoading(true);

    // Generate updated timestamp & refreshed summary
    const currentSummary = aiSummaryByIncident[id];
    if (currentSummary) {
      const refreshed: AISummary = {
        ...currentSummary,
        generated_at: new Date().toISOString(),
        summary_text: currentSummary.summary_text + " [Refreshed with real-time operational context]"
      };

      wsService.dispatchMessage({
        message_type: 'ai.analysis.completed',
        timestamp: new Date().toISOString(),
        payload: { incident_id: id, summary: refreshed }
      });
    }
    setIsDetailLoading(false);
  }, [aiSummaryByIncident, loadIncidents, loadIncidentDetail]);

  const openCitation = useCallback((citation: Citation) => {
    setActiveCitation(citation);
  }, []);

  const closeCitation = useCallback(() => {
    setActiveCitation(null);
  }, []);

  const simulateWSMessage = useCallback((type: WebSocketMessageType) => {
    const timestamp = new Date().toISOString();
    if (type === 'incident.created') {
      const newId = `inc-${Math.floor(1000 + Math.random() * 9000)}`;
      const mockNew: Incident = {
        incident_id: newId,
        event_id: `EVT-${Math.floor(1000 + Math.random() * 9000)}`,
        title: "Unscheduled UAV Hovering over Substation",
        severity: "high",
        threat_score: 81,
        confidence: 0.89,
        camera_id: "CAM-09",
        location_name: "North Radar Boundary Tower",
        timestamp_start: timestamp,
        timestamp_end: null,
        status: "open",
        reason_codes: ["UAV_DETECTION", "AIRSPACE_BREACH"],
        evidence_uri: "/evidence/clips/clip_uav_demo.mp4"
      };
      wsService.dispatchMessage({ message_type: 'incident.created', timestamp, payload: mockNew });
    } else if (type === 'incident.updated') {
      if (selectedIncidentId) {
        const target = incidents.find(i => i.incident_id === selectedIncidentId);
        if (target) {
          const updated: Incident = { ...target, status: 'investigating' };
          wsService.dispatchMessage({ message_type: 'incident.updated', timestamp, payload: updated });
        }
      }
    } else if (type === 'ai.analysis.completed') {
      if (selectedIncidentId && aiSummaryByIncident[selectedIncidentId]) {
        const existing = aiSummaryByIncident[selectedIncidentId];
        const updatedSummary: AISummary = {
          ...existing,
          generated_at: timestamp,
          summary_text: existing.summary_text + " [Updated with fresh multi-modal sensor fusion metrics]."
        };
        wsService.dispatchMessage({
          message_type: 'ai.analysis.completed',
          timestamp,
          payload: { incident_id: selectedIncidentId, summary: updatedSummary }
        });
      }
    }
  }, [incidents, selectedIncidentId, aiSummaryByIncident]);

  // Filtered Incidents calculation
  const filteredIncidents = useMemo(() => {
    return incidents.filter((inc) => {
      if (filters.searchQuery) {
        const q = filters.searchQuery.toLowerCase();
        const matchesQuery =
          inc.title.toLowerCase().includes(q) ||
          inc.incident_id.toLowerCase().includes(q) ||
          inc.location_name.toLowerCase().includes(q) ||
          inc.camera_id.toLowerCase().includes(q) ||
          inc.reason_codes.some((r) => r.toLowerCase().includes(q));
        if (!matchesQuery) return false;
      }

      if (filters.severities.length > 0 && !filters.severities.includes(inc.severity)) {
        return false;
      }

      if (filters.statuses.length > 0 && !filters.statuses.includes(inc.status)) {
        return false;
      }

      if (filters.camera_id && inc.camera_id !== filters.camera_id) {
        return false;
      }

      if (filters.minThreatScore > 0 && inc.threat_score < filters.minThreatScore) {
        return false;
      }

      if (filters.selectedReasonCode && !inc.reason_codes.includes(filters.selectedReasonCode)) {
        return false;
      }

      return true;
    });
  }, [incidents, filters]);

  const selectedIncident = useMemo(() => {
    return incidents.find((i) => i.incident_id === selectedIncidentId) || null;
  }, [incidents, selectedIncidentId]);

  return (
    <IntelligenceContext.Provider
      value={{
        incidents,
        selectedIncident,
        selectedIncidentId,
        aiSummaryByIncident,
        osintContextByIncident,
        tracksByIncident,
        timelineByIncident,
        filters,
        setFilter,
        resetFilters,
        filteredIncidents,
        isFilterOpen,
        toggleFilterOpen,
        isLoading,
        isDetailLoading,
        error,
        isStale,
        staleReason,
        wsConnectionState,
        isMockMode,
        health,
        toggleMockMode,
        reconnectAndRefresh,
        selectIncident,
        updateIncidentStatus,
        refreshAnalysis,
        activeCitation,
        openCitation,
        closeCitation,
        toastMessage,
        dismissToast,
        simulateWSMessage
      }}
    >
      {children}
    </IntelligenceContext.Provider>
  );
};

export const useIntelligence = () => {
  const context = useContext(IntelligenceContext);
  if (!context) {
    throw new Error('useIntelligence must be used within an IntelligenceProvider');
  }
  return context;
};
