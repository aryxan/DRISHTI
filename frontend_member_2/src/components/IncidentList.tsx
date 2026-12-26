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
  Sparkles,
} from 'lucide-react';
import { useIntelligence } from '../context/IntelligenceContext';
import { Incident, IncidentSeverity } from '../types/incident';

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

  // Close dropdown on Escape or outside click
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

  // Filter incidents for this dropdown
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

  const isSelectedCritical = selectedIncident?.severity === 'critical';
  const isSelectedHigh = selectedIncident?.severity === 'high';

  return (
    <div
      ref={containerRef}
      className={`w-full border rounded-2xl relative transition-all ${
        isOpen
          ? 'bg-white border-blue-500 ring-2 ring-blue-600/15 shadow-sm'
          : 'bg-slate-100/70 border-slate-200/90'
      }`}
    >
      {/* 1. Upper Section: Active Incidents Queue Header & Toggle Trigger */}
      <button
        onClick={() => setIsOpen(!isOpen)}
        className={`w-full flex items-center justify-between px-3.5 py-2 transition-colors cursor-pointer group text-left rounded-t-2xl ${
          !selectedIncident && !isOpen ? 'rounded-b-2xl' : ''
        } ${isOpen ? 'bg-blue-50/30' : 'hover:bg-slate-200/40'}`}
        aria-expanded={isOpen}
      >
        {/* Left Info: Icon, Queue Name, Counts */}
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="w-7 h-7 rounded-lg bg-slate-200/90 text-slate-600 border border-slate-300/70 flex items-center justify-center shrink-0">
            <AlertTriangle className="h-3.5 w-3.5 text-slate-600" />
          </div>

          <div className="flex items-center gap-1.5 flex-wrap min-w-0">
            <span className="text-[11px] font-mono font-bold tracking-wider text-slate-600 uppercase">
              ACTIVE INCIDENTS QUEUE
            </span>
            <span className="text-[9px] font-mono px-1.5 py-0.5 rounded-full bg-slate-200/70 border border-slate-300/70 text-slate-600 font-semibold">
              {incidents.length} LOADED
            </span>
            {criticalCount > 0 && (
              <span className="text-[9px] font-mono px-1.5 py-0.5 rounded-full bg-rose-50/80 text-rose-700/90 border border-rose-200/80 font-semibold flex items-center gap-1">
                <span className="w-1.5 h-1.5 rounded-full bg-rose-500" />
                {criticalCount} CRITICAL
              </span>
            )}
            {highCount > 0 && (
              <span className="text-[9px] font-mono px-1.5 py-0.5 rounded-full bg-amber-50/80 text-amber-700/90 border border-amber-200/80 font-semibold">
                {highCount} HIGH
              </span>
            )}
          </div>
        </div>

        {/* Right Toggle Action Button */}
        <div className="flex items-center gap-1.5 pl-3 shrink-0">
          <span className="text-[10px] font-mono font-semibold text-slate-600 hidden sm:inline-block">
            {isOpen ? 'COLLAPSE QUEUE' : 'VIEW ALL INCIDENTS'}
          </span>
          <div
            className={`w-6 h-6 rounded-md border flex items-center justify-center transition-all ${
              isOpen
                ? 'bg-blue-600 text-white border-blue-600'
                : 'bg-slate-200/70 text-slate-500 border-slate-300/80 group-hover:bg-blue-50 group-hover:text-blue-600 group-hover:border-blue-200'
            }`}
          >
            <ChevronDown
              className={`h-3.5 w-3.5 transition-transform duration-200 ${isOpen ? 'rotate-180' : ''}`}
            />
          </div>
        </div>
      </button>

      {/* 2. Lower Section inside the same outer Pill Box: Chosen Incident + Covering Dropdown */}
      <div className="relative border-t border-slate-200/80 rounded-b-2xl">
        {/* Current Chosen Incident (Lower Pill Box residing inside Upper Pill Box) */}
        <div className="p-2 bg-slate-200/35 rounded-b-2xl">
          {isLoading && !selectedIncident ? (
            <div className="bg-slate-50 border border-slate-200 rounded-xl p-2.5 animate-pulse h-14" />
          ) : selectedIncident ? (
            <div className="bg-slate-50/90 border border-slate-200/90 rounded-xl px-3 py-2.5 flex flex-col md:flex-row items-start md:items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <div
                  className={`px-2 py-1.5 rounded-lg border font-mono flex flex-col items-center justify-center shrink-0 ${
                    selectedIncident.threat_score >= 80
                      ? 'bg-rose-50/60 border-rose-200/80 text-rose-700/90'
                      : selectedIncident.threat_score >= 60
                      ? 'bg-amber-50/60 border-amber-200/80 text-amber-700/90'
                      : 'bg-slate-100 border-slate-200 text-slate-600'
                  }`}
                >
                  <Shield className="h-4.5 w-4.5 mb-0.5" />
                  <span className="text-[8px] font-bold leading-none">THREAT</span>
                  <span className="text-sm font-extrabold leading-tight mt-0.5">{selectedIncident.threat_score}</span>
                </div>

                <div>
                  <h2 className="text-sm font-semibold text-slate-800 leading-snug mb-1">
                    {selectedIncident.title}
                  </h2>

                  <div className="flex items-center gap-1.5 mb-1 flex-wrap">
                    <span className="font-mono text-[10px] font-semibold text-slate-700 bg-slate-200/60 border border-slate-300/70 px-1.5 py-0.5 rounded">
                      {selectedIncident.incident_id}
                    </span>
                    <span
                      className={`px-1.5 py-0.5 rounded text-[10px] font-mono font-semibold uppercase border ${
                        isSelectedCritical
                          ? 'bg-rose-50/70 text-rose-700 border-rose-200/80'
                          : isSelectedHigh
                          ? 'bg-amber-50/70 text-amber-700 border-amber-200/80'
                          : 'bg-slate-100 text-slate-600 border-slate-200'
                      }`}
                    >
                      {selectedIncident.severity}
                    </span>
                    <span className="px-1.5 py-0.5 rounded text-[10px] font-mono capitalize bg-slate-200/50 text-slate-600 border border-slate-300/70">
                      {selectedIncident.status}
                    </span>
                  </div>

                  <div className="flex items-center gap-3 text-[11px] font-mono text-slate-500 flex-wrap">
                    <span className="flex items-center gap-1 text-slate-600 font-medium">
                      <Video className="h-3 w-3 text-slate-400" />
                      {selectedIncident.camera_id}
                    </span>
                    <span className="flex items-center gap-1 text-slate-500">
                      <MapPin className="h-3 w-3 text-slate-400" />
                      {selectedIncident.location_name}
                    </span>
                    <span className="flex items-center gap-1 text-slate-500">
                      <Clock className="h-3 w-3 text-slate-400" />
                      START: {new Date(selectedIncident.timestamp_start).toUTCString()}
                    </span>
                  </div>
                </div>
              </div>

              {/* AI Model Confidence Badge */}
              <div className="flex items-center gap-2 bg-slate-100/90 border border-slate-200 rounded-lg px-2.5 py-2 font-mono text-[11px] shrink-0">
                <Sparkles className="h-3.5 w-3.5 text-slate-500" />
                <div>
                  <span className="text-[9px] text-slate-500 font-bold uppercase block leading-none mb-0.5">CONFIDENCE</span>
                  <span className="text-slate-700 font-bold leading-none">{(selectedIncident.confidence * 100).toFixed(0)}% ACCURACY</span>
                </div>
              </div>
            </div>
          ) : (
            <div className="bg-slate-50 border border-slate-200 rounded-xl p-4 text-center text-slate-500 font-mono text-xs">
              Click "VIEW ALL INCIDENTS" above to select an active incident.
            </div>
          )}
        </div>

        {/* Expanded Dropdown Menu — Completely Covers the Current Chosen Incident */}
        {isOpen && (
          <div className="absolute -inset-x-[1px] top-0 z-30 min-h-full bg-white border border-blue-500 border-t-0 rounded-b-2xl shadow-xl p-4 animate-fadeIn flex flex-col gap-3">
          {/* Controls Bar inside Dropdown: Search & Severity Filters */}
          <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3 border-b border-slate-200 pb-3">
            <div className="flex items-center gap-2 flex-1 max-w-md relative">
              <Search className="h-3.5 w-3.5 absolute left-3 top-2.5 text-slate-400" />
              <input
                type="text"
                placeholder="Search incidents by ID, title, camera, or location..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="w-full bg-slate-50 border border-slate-300 rounded-lg pl-8 pr-3 py-1.5 text-xs text-slate-800 placeholder-slate-400 focus:outline-none focus:border-slate-600 focus:bg-white"
              />
              {search && (
                <button
                  onClick={() => setSearch('')}
                  className="absolute right-2.5 top-2 text-slate-400 hover:text-slate-600 text-xs"
                >
                  ✕
                </button>
              )}
            </div>

            {/* Severity Quick Filters */}
            <div className="flex items-center gap-1.5 flex-wrap justify-between sm:justify-end">
              <span className="text-[10px] font-mono text-slate-400 font-bold uppercase mr-1">
                SEVERITY:
              </span>
              {(['all', 'critical', 'high', 'medium', 'low'] as const).map((sev) => {
                const isSelected = severityFilter === sev;
                return (
                  <button
                    key={sev}
                    onClick={() => setSeverityFilter(sev)}
                    className={`px-2.5 py-1 rounded text-[10px] font-mono uppercase font-bold transition border cursor-pointer ${
                      isSelected
                        ? sev === 'critical'
                          ? 'bg-rose-600 text-white border-rose-700'
                          : sev === 'high'
                          ? 'bg-amber-600 text-white border-amber-700'
                          : 'bg-blue-600 text-white border-blue-700'
                        : 'bg-slate-100 border-slate-200 text-slate-600 hover:bg-slate-200'
                    }`}
                  >
                    {sev}
                  </button>
                );
              })}

              {/* Close Button */}
              <button
                onClick={() => setIsOpen(false)}
                className="ml-2 p-1 text-slate-400 hover:text-slate-700 rounded-lg hover:bg-slate-100 transition cursor-pointer"
                title="Close dropdown queue"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
          </div>

          {/* Grid of All Incident Cards */}
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4 gap-3 max-h-[460px] overflow-y-auto p-1">
            {displayedIncidents.length === 0 ? (
              <div className="col-span-full text-center py-12 text-slate-400 font-mono text-xs">
                No active incidents matching your filter criteria.
              </div>
            ) : (
              displayedIncidents.map((inc: Incident) => {
                const isSelected = inc.incident_id === selectedIncidentId;
                const isCritical = inc.severity === 'critical';
                const isHigh = inc.severity === 'high';

                return (
                  <div
                    key={inc.incident_id}
                    onClick={() => {
                      selectIncident(inc.incident_id);
                      setIsOpen(false);
                    }}
                    className={`p-3.5 rounded-xl border transition-all cursor-pointer relative flex flex-col justify-between ${
                      isSelected
                        ? 'bg-blue-50/40 border-blue-600 ring-2 ring-blue-600/15 shadow-sm'
                        : 'bg-white border-slate-200 hover:border-slate-300 hover:bg-slate-50/60 shadow-2xs'
                    }`}
                  >
                    {/* Header Row: Title above Badges & Threat Score */}
                    <div>
                      <div className="flex items-start justify-between gap-2 mb-2">
                        <div className="flex flex-col gap-1.5 min-w-0">
                          {/* Incident Title */}
                          <h4 className="text-xs font-semibold text-slate-900 leading-snug line-clamp-2">
                            {inc.title}
                          </h4>

                          <div className="flex items-center gap-1.5 flex-wrap">
                            <span className="font-mono text-xs text-slate-900 font-bold bg-slate-100 border border-slate-300 px-1.5 py-0.5 rounded">
                              {inc.incident_id}
                            </span>
                            <span
                              className={`px-1.5 py-0.5 rounded text-[9px] font-mono font-bold uppercase ${
                                isCritical
                                  ? 'bg-rose-100 text-rose-800 border border-rose-300'
                                  : isHigh
                                  ? 'bg-amber-100 text-amber-800 border border-amber-300'
                                  : 'bg-blue-50 text-blue-800 border border-blue-200'
                              }`}
                            >
                              {inc.severity}
                            </span>
                            <span className="px-1.5 py-0.5 rounded text-[9px] font-mono capitalize bg-slate-100 text-slate-700 border border-slate-300">
                              {inc.status}
                            </span>
                          </div>
                        </div>

                        {/* Threat Score Gauge */}
                        <div
                          className={`flex flex-col items-center justify-center h-10 w-10 rounded-lg border font-mono shrink-0 ${
                            inc.threat_score >= 80
                              ? 'bg-rose-50 border-rose-300 text-rose-700'
                              : inc.threat_score >= 60
                              ? 'bg-amber-50 border-amber-300 text-amber-700'
                              : 'bg-slate-50 border-slate-300 text-slate-600'
                          }`}
                        >
                          <span className="text-[7px] text-slate-500 font-bold leading-none">THREAT</span>
                          <span className="text-xs font-bold leading-none mt-0.5">{inc.threat_score}</span>
                        </div>
                      </div>
                    </div>

                    {/* Footer Row: Metadata & Selection Indicator */}
                    <div className="mt-2 pt-2 border-t border-slate-100 flex items-center justify-between text-[10px] font-mono text-slate-500">
                      <div className="flex items-center gap-2 truncate">
                        <span className="flex items-center gap-1 text-slate-700 font-medium">
                          <Video className="h-3 w-3 text-slate-500" />
                          {inc.camera_id}
                        </span>
                        <span className="flex items-center gap-1 truncate text-slate-500">
                          <MapPin className="h-3 w-3 text-slate-400" />
                          {inc.location_name}
                        </span>
                      </div>

                      <div className="flex items-center gap-1.5 ml-2">
                        <span className="flex items-center gap-0.5 text-slate-500 whitespace-nowrap">
                          <Clock className="h-3 w-3" />
                          {new Date(inc.timestamp_start).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                        </span>
                        {isSelected && (
                          <span className="flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-blue-600 text-white text-[9px] font-bold">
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

