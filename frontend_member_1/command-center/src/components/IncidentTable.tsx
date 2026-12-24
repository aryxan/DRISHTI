import React, { useState, useEffect } from 'react';
import { Clock } from 'lucide-react';
import { useCommandCenter } from '../context/CommandCenterContext';
import type { IncidentCardData } from '../types/incident';

interface IncidentTableProps {
  onSelectIncident?: (incident: IncidentCardData) => void;
}

export const IncidentTable: React.FC<IncidentTableProps> = ({ onSelectIncident }) => {
  const { incidents, selectedIncident, setSelectedIncident } = useCommandCenter();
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
      return '12:00:00 AM';
    }
  };

  const getThreatScoreColor = (score: number) => {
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
      {/* Table Title matching reference screenshot */}
      <div className="flex items-center justify-between pb-3 mb-1 border-b border-slate-100">
        <h3 className="text-sm md:text-base font-bold text-[#0F172A] tracking-tight flex items-center gap-1.5 font-heading">
          Active Incidents <span className="text-[#1D4ED8] font-medium">(Live)</span>
        </h3>
        <div className="flex items-center gap-3">
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-[#F8FAFC] border border-slate-200 text-[11px] font-mono font-semibold text-[#0F172A]">
            <Clock className="w-3 h-3 text-[#1D4ED8]" />
            <span>{liveClockStr}</span>
          </span>
          <span className="text-[11px] font-mono text-slate-500 font-semibold">
            {incidents.length} Detected
          </span>
        </div>
      </div>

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
                  {/* ID */}
                  <td className="py-3 px-3 font-mono font-semibold text-slate-700">
                    {inc.event_id || inc.incident_id}
                  </td>

                  {/* Type */}
                  <td className="py-3 px-3 font-medium text-slate-900">
                    {inc.title}
                  </td>

                  {/* Camera */}
                  <td className="py-3 px-3 font-mono text-slate-600">
                    {inc.camera_id}
                  </td>

                  {/* Time */}
                  <td className="py-3 px-3 font-mono text-slate-600">
                    {formatTime(inc.timestamp_start)}
                  </td>

                  {/* Threat Score */}
                  <td className={`py-3 px-3 font-mono text-sm ${getThreatScoreColor(inc.threat_score)}`}>
                    {inc.threat_score}
                  </td>

                  {/* Status */}
                  <td className={`py-3 px-3 text-xs capitalize ${getStatusColor(inc.status)}`}>
                    {getStatusLabel(inc.status)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
};
