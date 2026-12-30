import React from 'react';
import { AlertCircle, ArrowUpRight, KeyRound, RefreshCw } from 'lucide-react';
import { useCommandCenter } from '../context/CommandCenterContext';
import type { IncidentCardData } from '../types/incident';
import {
  formatReadableEventTitle,
  IncidentStatusBadge,
  SeverityBadge,
  SkeletonTableRows,
} from './ui/CommandPrimitives';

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
    newlyReceivedIds,
    setSelectedIncident,
    refreshData,
  } = useCommandCenter();

  const formatTime = (isoString: string) => {
    try {
      const date = new Date(isoString);
      return date.toLocaleString(undefined, {
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
      });
    } catch {
      return 'Unavailable';
    }
  };

  return (
    <div className="bg-white rounded-[8px] border border-[#D9E2EC] w-full text-[#172C41] overflow-hidden">
      {/* Table Header */}
      <div className="px-5 py-4 border-b border-[#D9E2EC] flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-[18px] font-semibold text-[#172C41]">
            Active incidents
          </h3>
          <p className="text-[13px] text-[#465E73] mt-0.5">
            Live incident feed updated automatically as detections arrive.
          </p>
        </div>
        <div className="flex items-center gap-2.5">
          <span className="inline-flex items-center px-2.5 py-1 rounded-[6px] bg-[#F3F6FA] border border-[#D9E2EC] text-[12px] font-medium text-[#465E73] sa-tabular">
            {incidents.length} {incidents.length === 1 ? 'incident' : 'incidents'}
          </span>
          <button
            type="button"
            onClick={() => refreshData()}
            disabled={isLoading}
            title="Refresh incidents"
            aria-label="Refresh incidents"
            className="h-9 px-3 inline-flex items-center gap-1.5 rounded-[6px] border border-[#BFCDDC] bg-white hover:bg-[#F3F6FA] text-[13px] font-medium text-[#10365B] transition-colors cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {incidentsError ? (
        <div className="py-10 px-4 flex flex-col items-center justify-center text-center gap-3">
          <AlertCircle className="w-6 h-6 text-[#B54708]" />
          <p className="text-[13px] text-[#475467] max-w-lg">
            {authRequired
              ? 'Your session requires authentication to view live incidents.'
              : 'Unable to load incidents right now. Please try again.'}
          </p>
          <div className="flex items-center gap-2">
            {authRequired && onOpenAuth && (
              <button
                type="button"
                onClick={onOpenAuth}
                className="h-8 inline-flex items-center gap-1.5 px-3 rounded-[6px] bg-[#175CD3] hover:bg-[#1849A9] text-white text-[12px] font-medium cursor-pointer"
              >
                <KeyRound className="w-3.5 h-3.5" />
                Sign in
              </button>
            )}
            <button
              type="button"
              onClick={() => refreshData()}
              className="h-8 inline-flex items-center gap-1.5 px-3 rounded-[6px] border border-[#E4E7EC] bg-white hover:bg-[#F7F9FC] text-[#344054] text-[12px] font-medium cursor-pointer"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              Retry
            </button>
          </div>
        </div>
      ) : isLoading && incidents.length === 0 ? (
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse min-w-[760px]">
            <thead>
              <tr className="bg-[#E8EFF7] border-b border-[#D9E2EC] text-[13px] font-semibold text-[#10365B]">
                <th className="py-2.5 px-4">Incident</th>
                <th className="py-2.5 px-4">Camera</th>
                <th className="py-2.5 px-4">Location</th>
                <th className="py-2.5 px-4">Detected at</th>
                <th className="py-2.5 px-4">Threat score</th>
                <th className="py-2.5 px-4">Severity</th>
                <th className="py-2.5 px-4">Status</th>
                <th className="py-2.5 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody>
              <SkeletonTableRows rows={4} cols={8} />
            </tbody>
          </table>
        </div>
      ) : incidents.length === 0 ? (
        <div className="py-10 px-4 text-center text-[13px] text-[#667085]">
          No active incidents recorded.
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse min-w-[760px]">
            <thead>
              <tr className="bg-[#E8EFF7] border-b border-[#D9E2EC] text-[13px] font-semibold text-[#10365B]">
                <th className="py-2.5 px-4">Incident</th>
                <th className="py-2.5 px-4">Camera</th>
                <th className="py-2.5 px-4">Location</th>
                <th className="py-2.5 px-4">Detected at</th>
                <th className="py-2.5 px-4">Threat score</th>
                <th className="py-2.5 px-4">Severity</th>
                <th className="py-2.5 px-4">Status</th>
                <th className="py-2.5 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#D9E2EC] text-[14px]">
              {incidents.slice(0, 6).map((inc) => {
                const isSelected = selectedIncident?.incident_id === inc.incident_id;
                const isNew = newlyReceivedIds.has(inc.incident_id);
                return (
                  <tr
                    key={inc.incident_id}
                    onClick={() => {
                      setSelectedIncident(inc);
                      onSelectIncident?.(inc);
                    }}
                    className={`hover:bg-[#F1F6FC] transition-colors cursor-pointer ${
                      isSelected ? 'bg-[#EAF2FA]' : ''
                    } ${isNew ? 'cc-new-highlight' : ''}`}
                  >
                    <td className="py-3 px-4 font-medium text-[#101828]">
                      {formatReadableEventTitle(inc.title || inc.event_type)}
                    </td>
                    <td className="py-3 px-4 text-[#475467] font-mono text-[12px]">
                      {inc.camera_id}
                    </td>
                    <td className="py-3 px-4 text-[#475467]">
                      {inc.location_name || 'Monitored zone'}
                    </td>
                    <td className="py-3 px-4 text-[#475467] sa-tabular whitespace-nowrap">
                      {formatTime(inc.timestamp_start)}
                    </td>
                    <td className="py-3 px-4 font-semibold sa-tabular text-[#101828]">
                      {inc.threat_score !== null ? `${inc.threat_score}/100` : 'Pending'}
                    </td>
                    <td className="py-3 px-4">
                      <SeverityBadge severity={inc.severity} />
                    </td>
                    <td className="py-3 px-4">
                      <IncidentStatusBadge status={inc.status} />
                    </td>
                    <td className="py-3 px-4 text-right">
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          setSelectedIncident(inc);
                          onSelectIncident?.(inc);
                        }}
                        className="h-7 px-2.5 inline-flex items-center gap-1 rounded-[6px] border border-[#E4E7EC] bg-white hover:bg-[#F7F9FC] text-[12px] font-medium text-[#344054] cursor-pointer"
                      >
                        <span>Details</span>
                        <ArrowUpRight className="w-3.5 h-3.5" />
                      </button>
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
