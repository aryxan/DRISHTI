import React, { useState, useEffect } from 'react';
import { AlertCircle, Clock, KeyRound, RefreshCw } from 'lucide-react';
import { useCommandCenter } from '../context/CommandCenterContext';
import type { IncidentCardData } from '../types/incident';

interface IncidentTableProps {
  onSelectIncident?: (incident: IncidentCardData) => void;
  onOpenAuth?: () => void;
}

export const IncidentTable: React.FC<IncidentTableProps> = ({
  onSelectIncident,
  onOpenAuth,
}) => {
  const {
    incidents,
    incidentsError,
    authRequired,
    isLoading,
    selectedIncident,
    setSelectedIncident,
    refreshData,
  } = useCommandCenter();
  const [now, setNow] = useState(() => new Date());

  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  const liveClockStr = now.toLocaleTimeString('en-US', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: true,
  });

  const formatTime = (isoString: string) => {
    try {
      const date = new Date(isoString);
      return date.toLocaleTimeString('en-US', {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        hour12: true,
      });
    } catch {
      return 'N/A';
    }
  };

  const getThreatScoreColor = (score: number | null) => {
    if (score === null) return 'text-slate-400 font-medium';
    if (score >= 75) return 'text-red-600 font-bold';
    if (score >= 50) return 'text-emerald-600 font-bold';
    return 'text-slate-600 font-semibold';
  };

  const getStatusColor = (status: string) => {
    switch (status.toLowerCase()) {
      case 'open':
        return 'text-red-600 font-bold';
      case 'review':
        return 'text-amber-500 font-bold';
      case 'investigating':
        return 'text-emerald-600 font-bold';
      case 'acknowledged':
        return 'text-blue-600 font-bold';
      default:
        return 'text-slate-600 font-semibold';
    }
  };

  const getStatusLabel = (status: string) => {
    switch (status.toLowerCase()) {
      case 'open':
        return 'Open';
      case 'review':
        return 'Review';
      case 'investigating':
        return 'Investigating';
      case 'acknowledged':
        return 'Acknowledged';
      case 'resolved':
        return 'Resolved';
      default:
        return status;
    }
  };

  return (
    <div className="bg-white rounded-2xl border border-slate-200/90 shadow-[0_10px_30px_-5px_rgba(15,23,42,0.06),0_4px_12px_-2px_rgba(15,23,42,0.04)] hover:shadow-[0_16px_36px_-6px_rgba(29,78,216,0.09),0_6px_16px_-3px_rgba(15,23,42,0.05)] transition-all duration-300 p-4 w-full text-[#0F172A]">
      {/* Table Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 pb-3 mb-1 border-b border-slate-100">
        <h3 className="text-sm md:text-base font-bold text-[#0F172A] tracking-tight flex items-center gap-1.5 font-heading">
          Active Incidents <span className="text-[#1D4ED8] font-medium">(Live)</span>
        </h3>
        <div className="flex items-center gap-2.5">
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-[#F8FAFC] border border-slate-200 text-[11px] font-mono font-semibold text-[#0F172A]">
            <Clock className="w-3 h-3 text-[#1D4ED8]" />
            <span>{liveClockStr}</span>
          </span>
          <span className="text-[11px] font-mono text-slate-500 font-semibold">
            {incidents.length} Detected
          </span>
          <button
            type="button"
            onClick={() => refreshData()}
            disabled={isLoading}
            title="Refresh incidents from backend"
            className="p-1.5 rounded-lg border border-slate-200 bg-[#F8FAFC] hover:bg-slate-100 text-slate-600 cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {incidentsError ? (
        <div className="py-8 px-4 flex flex-col items-center justify-center text-center gap-3">
          <AlertCircle className="w-6 h-6 text-amber-600" />
          <p className="text-xs font-mono text-slate-700 max-w-lg">{incidentsError}</p>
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
      ) : incidents.length === 0 ? (
        <div className="py-8 px-4 text-center text-xs font-mono text-slate-500">
          {isLoading
            ? 'Syncing live incidents from backend...'
            : 'No active incidents returned by backend.'}
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse min-w-[620px]">
            <thead>
              <tr className="border-b border-slate-100 text-[11px] font-mono text-slate-400 font-bold uppercase tracking-wider">
                <th className="py-2.5 px-3">ID</th>
                <th className="py-2.5 px-3">Type</th>
                <th className="py-2.5 px-3">Camera</th>
                <th className="py-2.5 px-3">Time</th>
                <th className="py-2.5 px-3">Threat Score</th>
                <th className="py-2.5 px-3">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-50 text-xs font-sans">
              {incidents.slice(0, 5).map((inc) => {
                const isSelected = selectedIncident?.incident_id === inc.incident_id;
                return (
                  <tr
                    key={inc.incident_id}
                    onClick={() => {
                      setSelectedIncident(inc);
                      onSelectIncident?.(inc);
                    }}
                    className={`hover:bg-[#F8FAFC] transition-colors cursor-pointer ${
                      isSelected ? 'bg-[#1D4ED8]/5 font-semibold' : ''
                    }`}
                  >
                    <td className="py-3 px-3 font-mono font-semibold text-slate-700">
                      {inc.event_id || inc.incident_id}
                    </td>
                    <td className="py-3 px-3 font-medium text-slate-900">{inc.title}</td>
                    <td className="py-3 px-3 font-mono text-slate-600">{inc.camera_id}</td>
                    <td className="py-3 px-3 font-mono text-slate-600">
                      {formatTime(inc.timestamp_start)}
                    </td>
                    <td className={`py-3 px-3 font-mono text-sm ${getThreatScoreColor(inc.threat_score)}`}>
                      {inc.threat_score !== null ? inc.threat_score : 'N/A'}
                    </td>
                    <td className={`py-3 px-3 text-xs capitalize ${getStatusColor(inc.status)}`}>
                      {getStatusLabel(inc.status)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
