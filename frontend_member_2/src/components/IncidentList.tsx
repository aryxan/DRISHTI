import React, { useState, useRef, useEffect } from 'react';
import {
  AlertTriangle,
  Clock,
  MapPin,
  Video,
  ChevronDown,
  Search,
  Check,
  X,
  Shield,
} from 'lucide-react';
import { useIntelligence } from '../context/IntelligenceContext';
import { Incident, IncidentSeverity } from '../types/incident';
import { SeverityBadge, IncidentStatusBadge } from './ui/CommandPrimitives';

export const IncidentList: React.FC = () => {
  const {
    incidents,
    selectedIncidentId,
    selectedIncident,
    selectIncident,
    isLoading,
  } = useIntelligence();

  const [isOpen, setIsOpen] = useState(false);
  const [search, setSearch] = useState('');
  const [severityFilter, setSeverityFilter] = useState<IncidentSeverity | 'all'>('all');
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setIsOpen(false);
      }
    };

    if (isOpen) {
      document.addEventListener('mousedown', handleClickOutside);
      document.addEventListener('keydown', handleKeyDown);
    }
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [isOpen]);

  const criticalCount = incidents.filter((i) => i.severity === 'critical').length;
  const highCount = incidents.filter((i) => i.severity === 'high').length;

  const displayedIncidents = incidents.filter((inc) => {
    const matchesSearch =
      search === '' ||
      inc.incident_id.toLowerCase().includes(search.toLowerCase()) ||
      inc.title.toLowerCase().includes(search.toLowerCase()) ||
      inc.camera_id.toLowerCase().includes(search.toLowerCase()) ||
      inc.location_name.toLowerCase().includes(search.toLowerCase());

    const matchesSeverity = severityFilter === 'all' || inc.severity === severityFilter;

    return matchesSearch && matchesSeverity;
  });

  return (
    <div
      ref={containerRef}
      className={`w-full border rounded-[12px] relative transition-all ${
        isOpen
          ? 'bg-white border-[#175999] ring-2 ring-[#175999]/15 shadow-sm'
          : 'bg-[#E8EFF7]/65 border-[#D9E2EC]'
      }`}
    >
      {/* 1. Upper Section: Active Incidents Queue Header & Toggle Trigger */}
      <button
        type="button"
        onClick={() => setIsOpen(!isOpen)}
        className={`w-full flex items-center justify-between px-4 py-2.5 transition-colors cursor-pointer group text-left rounded-t-[12px] ${
          !selectedIncident && !isOpen ? 'rounded-b-[12px]' : ''
        } ${isOpen ? 'bg-[#EAF2FA]' : 'hover:bg-[#E8EFF7]'}`}
        aria-expanded={isOpen}
      >
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="w-7 h-7 rounded-[8px] bg-[#EAF2FA] text-[#175999] border border-[#D9E2EC] flex items-center justify-center shrink-0">
            <AlertTriangle className="h-3.5 w-3.5" />
          </div>

          <div className="flex items-center gap-2 flex-wrap min-w-0">
            <span className="text-[12px] font-semibold tracking-wide text-[#10365B] uppercase">
              ACTIVE INCIDENTS QUEUE
            </span>
            <span className="text-[11px] font-medium px-2 py-0.5 rounded-full bg-white border border-[#D9E2EC] text-[#465E73] sa-tabular">
              {incidents.length} LOADED
            </span>
            {criticalCount > 0 && (
              <span className="text-[11px] font-medium px-2 py-0.5 rounded-full bg-[#FEF3F2] text-[#B42318] border border-[#FECDCA] flex items-center gap-1 sa-tabular">
                <span className="w-1.5 h-1.5 rounded-full bg-[#B42318]" />
                {criticalCount} CRITICAL
              </span>
            )}
            {highCount > 0 && (
              <span className="text-[11px] font-medium px-2 py-0.5 rounded-full bg-[#FFF6ED] text-[#C4320A] border border-[#F9DBAF] sa-tabular">
                {highCount} HIGH
              </span>
            )}
          </div>
        </div>

        <div className="flex items-center gap-2 pl-3 shrink-0">
          <span className="text-[11px] font-semibold text-[#10365B] hidden sm:inline-block">
            {isOpen ? 'COLLAPSE QUEUE' : 'VIEW ALL INCIDENTS'}
          </span>
          <div
            className={`w-6 h-6 rounded-[6px] border flex items-center justify-center transition-all ${
              isOpen
                ? 'bg-[#175999] text-white border-[#175999]'
                : 'bg-white text-[#10365B] border-[#BFCDDC] group-hover:bg-[#175999] group-hover:text-white group-hover:border-[#175999]'
            }`}
          >
            <ChevronDown
              className={`h-3.5 w-3.5 transition-transform duration-200 ${isOpen ? 'rotate-180' : ''}`}
            />
          </div>
        </div>
      </button>

      {/* 2. Lower Section inside same Pill Box: Chosen Incident + Covering Dropdown */}
      <div className="relative border-t border-[#D9E2EC] rounded-b-[12px]">
        <div className="p-2.5 bg-[#F3F6FA]/70 rounded-b-[12px]">
          {isLoading && !selectedIncident ? (
            <div className="bg-white border border-[#E4E7EC] rounded-[8px] p-3 animate-pulse h-14" />
          ) : selectedIncident ? (
            <div className="bg-white border border-[#E4E7EC] rounded-[8px] px-3.5 py-2.5 flex flex-col md:flex-row items-start md:items-center justify-between gap-3">
              <div className="flex items-center gap-3">
                <div
                  className={`px-2.5 py-1.5 rounded-[8px] border flex flex-col items-center justify-center shrink-0 sa-tabular ${
                    selectedIncident.threat_score >= 80
                      ? 'bg-[#FEF3F2] border-[#FECDCA] text-[#B42318]'
                      : selectedIncident.threat_score >= 60
                      ? 'bg-[#FFF6ED] border-[#F9DBAF] text-[#C4320A]'
                      : 'bg-[#F8FAFC] border-[#E4E7EC] text-[#465E73]'
                  }`}
                >
                  <Shield className="h-4 w-4 mb-0.5" />
                  <span className="text-[9px] font-bold leading-none">THREAT</span>
                  <span className="text-[14px] font-bold leading-tight mt-0.5">
                    {selectedIncident.threat_score}
                  </span>
                </div>

                <div>
                  <h2 className="text-[14px] font-semibold text-[#101828] leading-snug mb-1">
                    {selectedIncident.title}
                  </h2>

                  <div className="flex items-center gap-1.5 mb-1 flex-wrap">
                    <span className="font-mono text-[11px] font-medium text-[#172C41] bg-[#F3F6FA] border border-[#D9E2EC] px-2 py-0.5 rounded-[6px]">
                      {selectedIncident.incident_id}
                    </span>
                    <SeverityBadge severity={selectedIncident.severity} />
                    <IncidentStatusBadge status={selectedIncident.status} />
                  </div>

                  <div className="flex items-center gap-3 text-[12px] text-[#465E73] flex-wrap sa-tabular">
                    <span className="flex items-center gap-1 font-medium text-[#172C41]">
                      <Video className="h-3.5 w-3.5 text-[#175999]" />
                      {selectedIncident.camera_id}
                    </span>
                    <span className="flex items-center gap-1">
                      <MapPin className="h-3.5 w-3.5 text-[#465E73]" />
                      {selectedIncident.location_name}
                    </span>
                    <span className="flex items-center gap-1">
                      <Clock className="h-3.5 w-3.5 text-[#465E73]" />
                      START: {new Date(selectedIncident.timestamp_start).toUTCString()}
                    </span>
                  </div>
                </div>
              </div>
            </div>
          ) : (
            <div className="bg-white border border-[#E4E7EC] rounded-[8px] p-4 text-center text-[#465E73] text-[13px]">
              Click &quot;VIEW ALL INCIDENTS&quot; above to select an active incident.
            </div>
          )}
        </div>

        {/* Expanded Dropdown Menu — Completely Covers the Current Chosen Incident */}
        {isOpen && (
          <div className="absolute -inset-x-[1px] top-0 z-30 min-h-full bg-white border border-[#175999] border-t-0 rounded-b-[12px] shadow-xl p-4 animate-fadeIn flex flex-col gap-3">
            <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3 border-b border-[#D9E2EC] pb-3">
              <div className="flex items-center gap-2 flex-1 max-w-md relative">
                <Search className="h-4 w-4 absolute left-3 top-1/2 -translate-y-1/2 text-[#465E73]" />
                <input
                  type="text"
                  placeholder="Search incidents by ID, title, camera, or location..."
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  className="w-full h-9 bg-[#F8FAFC] border border-[#D9E2EC] rounded-[8px] pl-9 pr-8 text-[13px] text-[#172C41] placeholder:text-[#6B7F93] focus:outline-none focus:border-[#175999] focus:bg-white"
                />
                {search && (
                  <button
                    type="button"
                    onClick={() => setSearch('')}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[#465E73] hover:text-[#172C41] text-xs cursor-pointer"
                  >
                    ✕
                  </button>
                )}
              </div>

              <div className="flex items-center gap-1.5 flex-wrap justify-between sm:justify-end">
                <span className="text-[11px] font-semibold text-[#465E73] uppercase mr-1">
                  SEVERITY:
                </span>
                {(['all', 'critical', 'high', 'medium', 'low'] as const).map((sev) => {
                  const isSelected = severityFilter === sev;
                  return (
                    <button
                      key={sev}
                      type="button"
                      onClick={() => setSeverityFilter(sev)}
                      className={`px-2.5 py-1 rounded-[6px] text-[11px] uppercase font-medium transition border cursor-pointer ${
                        isSelected
                          ? sev === 'critical'
                            ? 'bg-[#B42318] text-white border-[#B42318]'
                            : sev === 'high'
                            ? 'bg-[#C4320A] text-white border-[#C4320A]'
                            : 'bg-[#175999] text-white border-[#175999]'
                          : 'bg-[#F8FAFC] border-[#D9E2EC] text-[#465E73] hover:bg-[#E8EFF7]'
                      }`}
                    >
                      {sev}
                    </button>
                  );
                })}

                <button
                  type="button"
                  onClick={() => setIsOpen(false)}
                  className="ml-2 p-1 text-[#465E73] hover:text-[#172C41] rounded-[6px] hover:bg-[#F3F6FA] transition cursor-pointer"
                  title="Close dropdown queue"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4 gap-3 max-h-[460px] overflow-y-auto p-1">
              {displayedIncidents.length === 0 ? (
                <div className="col-span-full text-center py-12 text-[#465E73] text-[13px]">
                  No active incidents matching your filter criteria.
                </div>
              ) : (
                displayedIncidents.map((inc: Incident) => {
                  const isSelected = inc.incident_id === selectedIncidentId;

                  return (
                    <div
                      key={inc.incident_id}
                      onClick={() => {
                        selectIncident(inc.incident_id);
                        setIsOpen(false);
                      }}
                      className={`p-3.5 rounded-[10px] border transition-all cursor-pointer relative flex flex-col justify-between ${
                        isSelected
                          ? 'bg-[#EAF2FA] border-[#175999] ring-1 ring-[#175999]'
                          : 'bg-white border-[#E4E7EC] hover:border-[#175999]/50 hover:bg-[#F7F9FC]'
                      }`}
                    >
                      <div>
                        <div className="flex items-start justify-between gap-2 mb-2">
                          <div className="flex flex-col gap-1.5 min-w-0">
                            <h4 className="text-[13px] font-semibold text-[#101828] leading-snug line-clamp-2">
                              {inc.title}
                            </h4>

                            <div className="flex items-center gap-1.5 flex-wrap">
                              <span className="font-mono text-[11px] text-[#172C41] font-medium bg-[#F3F6FA] border border-[#D9E2EC] px-1.5 py-0.5 rounded-[4px]">
                                {inc.incident_id}
                              </span>
                              <SeverityBadge severity={inc.severity} />
                              <IncidentStatusBadge status={inc.status} />
                            </div>
                          </div>

                          <div
                            className={`flex flex-col items-center justify-center h-10 w-10 rounded-[8px] border shrink-0 sa-tabular ${
                              inc.threat_score >= 80
                                ? 'bg-[#FEF3F2] border-[#FECDCA] text-[#B42318]'
                                : inc.threat_score >= 60
                                ? 'bg-[#FFF6ED] border-[#F9DBAF] text-[#C4320A]'
                                : 'bg-[#F8FAFC] border-[#E4E7EC] text-[#465E73]'
                            }`}
                          >
                            <span className="text-[8px] font-bold leading-none">THREAT</span>
                            <span className="text-[13px] font-bold leading-none mt-0.5">
                              {inc.threat_score}
                            </span>
                          </div>
                        </div>
                      </div>

                      <div className="mt-2 pt-2 border-t border-[#E4E7EC] flex items-center justify-between text-[11px] text-[#465E73] sa-tabular">
                        <div className="flex items-center gap-2 truncate">
                          <span className="flex items-center gap-1 text-[#172C41] font-medium font-mono">
                            <Video className="h-3 w-3 text-[#175999]" />
                            {inc.camera_id}
                          </span>
                          <span className="flex items-center gap-1 truncate">
                            <MapPin className="h-3 w-3 text-[#465E73]" />
                            {inc.location_name}
                          </span>
                        </div>

                        <div className="flex items-center gap-1.5 ml-2">
                          <span className="flex items-center gap-0.5 whitespace-nowrap">
                            <Clock className="h-3 w-3" />
                            {new Date(inc.timestamp_start).toLocaleTimeString([], {
                              hour: '2-digit',
                              minute: '2-digit',
                            })}
                          </span>
                          {isSelected && (
                            <span className="flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-[#175999] text-white text-[10px] font-bold">
                              <Check className="h-2.5 w-2.5" />
                            </span>
                          )}
                        </div>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
