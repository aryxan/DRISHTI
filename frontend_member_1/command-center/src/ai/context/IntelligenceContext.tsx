import React, { createContext, useContext, useState, useEffect, useCallback, useMemo, useRef } from 'react';
import type { Incident, IncidentFilterOptions } from '../types/incident';
import type { AISummary, AISummaryByIncident, Citation } from '../types/ai';
import type { OSINTContextByIncident } from '../types/osint';
import type { TrackTrajectory } from '../types/track';
import type { TimelineEvent } from '../types/timeline';
import type { WebSocketMessage, WSConnectionState, SystemHealthData } from '../types/websocket';

import {
  apiService,
  type BackendIncidentOut,
  buildAISummaryFromIncident,
  mapBackendIncident,
} from '../services/api';
import { wsService } from '../../services/websocket';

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
  health: SystemHealthData | null;
  reconnectAndRefresh: () => Promise<void>;

  selectIncident: (id: string) => void;
  refreshAnalysis: (id: string) => Promise<void>;

  activeCitation: Citation | null;
  openCitation: (citation: Citation) => void;
  closeCitation: () => void;

  toastMessage: { text: string; type: 'info' | 'success' | 'warning' } | null;
  dismissToast: () => void;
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
  const [tracksByIncident] = useState<Record<string, TrackTrajectory[]>>({});
  const timelineByIncident = useMemo(() => {
    const events: Record<string, TimelineEvent[]> = {};
    for (const incident of incidents) {
      events[incident.incident_id] = [{
        event_id: incident.event_id,
        incident_id: incident.incident_id,
        timestamp: incident.timestamp_start,
        event_type: 'detection',
        description: incident.title,
        actor: incident.camera_id,
        severity: incident.severity,
      }];
    }
    return events;
  }, [incidents]);

  const [filters, setFiltersState] = useState<IncidentFilterOptions>(defaultFilters);
  const [isFilterOpen, setIsFilterOpen] = useState<boolean>(false);
  const toggleFilterOpen = useCallback(() => setIsFilterOpen((prev) => !prev), []);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [isDetailLoading, setIsDetailLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const [isStale, setIsStale] = useState<boolean>(false);
  const [staleReason, setStaleReason] = useState<string | null>(null);

  const [wsConnectionState, setWsConnectionState] = useState<WSConnectionState>(wsService.getState());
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
      void healthRequest.then(healthData => {
        if (current === generation.current) setHealth({
          ...healthData,
          open_incidents_count: data.filter(i => i.status === 'open').length,
        });
      });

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
        apiService.getOSINTContext(id)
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

    const unsubMsg = wsService.onMessage((msg: WebSocketMessage) => {


      if (msg.message_type === 'incident.created') {
        const rawPayload = msg.payload as BackendIncidentOut | Incident;
        if (rawPayload && ('incident_id' in rawPayload || 'id' in rawPayload || 'event_id' in rawPayload)) {
          const newInc = mapBackendIncident(rawPayload as BackendIncidentOut);
          setIncidents((prev) => [newInc, ...prev.filter((i) => i.incident_id !== newInc.incident_id)]);
          const derivedSummary = buildAISummaryFromIncident(newInc);
          if (derivedSummary) {
            setAiSummaryByIncident((prev) => ({ ...prev, [newInc.incident_id]: derivedSummary }));
          }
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

  const reconnectAndRefresh = useCallback(async () => {
    wsService.reconnectNow();
    await loadIncidents();
  }, [loadIncidents]);

  const selectIncident = useCallback((id: string) => {
    setSelectedIncidentId(id);
  }, []);

  const refreshAnalysis = useCallback(async (id: string) => {
    await loadIncidents();
    if (incidentsRef.current.some(i => i.incident_id === id)) await loadIncidentDetail(id);
  }, [loadIncidents, loadIncidentDetail]);

  const openCitation = useCallback((citation: Citation) => {
    setActiveCitation(citation);
  }, []);

  const closeCitation = useCallback(() => {
    setActiveCitation(null);
  }, []);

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
        health,
        reconnectAndRefresh,
        selectIncident,
        refreshAnalysis,
        activeCitation,
        openCitation,
        closeCitation,
        toastMessage,
        dismissToast,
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
