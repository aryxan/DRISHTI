import React, { useState } from 'react';
import { useCommandCenter } from '../context/CommandCenterContext';
import { IncidentCard } from './IncidentCard';
import type { IncidentStatus } from '../types/incident';
import { AlertCircle, KeyRound, RefreshCw, Search, ShieldAlert } from 'lucide-react';

interface IncidentPanelProps {
  onViewEvidence: (uri: string, title: string) => void;
  onOpenAuth?: () => void;
}

export const IncidentPanel: React.FC<IncidentPanelProps> = ({ onViewEvidence, onOpenAuth }) => {
  const {
    incidents,
    incidentsError,
    authRequired,
    isLoading,
    selectedIncident,
    setSelectedIncident,
    filterSeverity,
    setFilterSeverity,
    filterStatus,
    setFilterStatus,
    refreshData,
  } = useCommandCenter();

  const [searchQuery, setSearchQuery] = useState('');

  const filteredIncidents = incidents.filter((inc) => {
    if (filterSeverity !== 'ALL' && inc.severity !== filterSeverity) {
      return false;
    }
    if (filterStatus !== 'ALL' && inc.status !== filterStatus) {
      return false;
    }
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      const matchTitle = inc.title.toLowerCase().includes(q);
      const matchLocation = inc.location_name.toLowerCase().includes(q);
      const matchCam = inc.camera_id.toLowerCase().includes(q);
      const matchId = inc.incident_id.toLowerCase().includes(q);
      const matchReason = inc.reason_codes.some((r) => r.toLowerCase().includes(q));
      return matchTitle || matchLocation || matchCam || matchId || matchReason;
    }
    return true;
  });

  const openCount = incidents.filter((i) => i.status === 'open').length;

  return (
    <div className="flex flex-col h-full bg-white border border-slate-200 rounded-xl overflow-hidden shadow-xs">
      {/* Header */}
      <div className="p-3.5 bg-slate-50 border-b border-slate-200 flex flex-col gap-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <ShieldAlert className="w-4 h-4 text-red-600" />
            <h3 className="text-sm font-bold text-slate-800 uppercase tracking-wider font-heading">
              Active Incident Queue
            </h3>
          </div>
          <div className="flex items-center gap-2 font-mono text-xs">
            <span className="px-2 py-0.5 rounded bg-red-100 text-red-800 border border-red-200 font-bold">
              {openCount} OPEN
            </span>
            <span className="text-slate-400">|</span>
            <span className="text-slate-600 font-medium">{incidents.length} TOTAL</span>
            <button
              type="button"
              onClick={() => refreshData()}
              disabled={isLoading}
              title="Refresh incidents"
              className="p-1 rounded border border-slate-300 bg-white hover:bg-slate-100 text-slate-600 cursor-pointer disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} />
            </button>
          </div>
        </div>

        {/* Search Bar */}
        <div className="relative">
          <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            placeholder="Search incident, location, or reason code..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full bg-white border border-slate-300 rounded-lg pl-9 pr-3 py-1.5 text-xs text-slate-900 placeholder-slate-400 focus:outline-none focus:border-slate-800 transition-colors shadow-2xs"
          />
        </div>

        {/* Severity Filters */}
        <div className="flex items-center justify-between gap-1 overflow-x-auto text-[11px] font-mono no-scrollbar">
          <div className="flex items-center gap-1">
            {(['ALL', 'critical', 'high', 'medium', 'low'] as const).map((sev) => (
              <button
                key={sev}
                onClick={() => setFilterSeverity(sev)}
                className={`px-2 py-0.5 rounded uppercase transition-colors shrink-0 cursor-pointer ${
                  filterSeverity === sev
                    ? 'bg-[#1D4ED8] text-white font-bold shadow-2xs'
                    : 'bg-slate-200/70 text-[#0F172A] hover:bg-slate-300/80'
                }`}
              >
                {sev}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-1">
            {(['ALL', 'open', 'acknowledged'] as (IncidentStatus | 'ALL')[]).map((st) => (
              <button
                key={st}
                onClick={() => setFilterStatus(st)}
                className={`px-2 py-0.5 rounded text-[10px] uppercase transition-colors shrink-0 cursor-pointer ${
                  filterStatus === st
                    ? 'bg-[#1D4ED8] text-white font-bold border border-[#1D4ED8] shadow-2xs'
                    : 'text-slate-600 hover:text-[#0F172A] hover:bg-slate-200/60'
                }`}
              >
                {st}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Incidents List */}
      <div className="p-3 flex-1 overflow-y-auto space-y-3 bg-slate-50/50">
        {incidentsError ? (
          <div className="h-48 flex flex-col items-center justify-center text-center gap-3 px-4">
            <AlertCircle className="w-6 h-6 text-amber-600" />
            <p className="text-xs font-mono text-slate-700 max-w-md">{incidentsError}</p>
            <div className="flex items-center gap-2">
              {authRequired && onOpenAuth && (
                <button
                  type="button"
                  onClick={onOpenAuth}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#1D4ED8] hover:bg-[#1E40AF] text-white text-xs font-semibold cursor-pointer"
                >
                  <KeyRound className="w-3.5 h-3.5" />
                  Set Bearer JWT
                </button>
              )}
              <button
                type="button"
                onClick={() => refreshData()}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold cursor-pointer"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                Retry
              </button>
            </div>
          </div>
        ) : filteredIncidents.length === 0 ? (
          <div className="h-48 flex flex-col items-center justify-center text-slate-400 text-xs">
            <AlertCircle className="w-6 h-6 mb-2 text-slate-400" />
            {isLoading ? 'Loading live incidents...' : 'No incidents match current filters.'}
          </div>
        ) : (
          filteredIncidents.map((incident) => (
            <IncidentCard
              key={incident.incident_id}
              incident={incident}
              isSelected={selectedIncident?.incident_id === incident.incident_id}
              onSelect={(inc) => setSelectedIncident(inc)}
              onViewEvidence={onViewEvidence}
            />
          ))
        )}
      </div>
    </div>
  );
};
