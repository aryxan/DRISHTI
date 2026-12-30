import React, { useMemo, useState } from 'react';
import { useCommandCenter } from '../context/CommandCenterContext';
import type { IncidentSeverity, IncidentStatus } from '../types/incident';
import {
  formatReadableEventTitle,
  IncidentStatusBadge,
  SeverityBadge,
  SkeletonTableRows,
} from './ui/CommandPrimitives';
import {
  AlertCircle,
  Check,
  Copy,
  Download,
  KeyRound,
  RefreshCw,
  Search,
  X,
} from 'lucide-react';

interface ReportsViewProps {
  onOpenAuth: () => void;
}

const PAGE_SIZE = 15;

export const ReportsView: React.FC<ReportsViewProps> = ({ onOpenAuth }) => {
  const {
    incidents,
    cameras,
    auditLogs,
    auditLogsAvailable,
    incidentsError,
    authRequired,
    isLoading,
    refreshData,
  } = useCommandCenter();

  const [severityFilter, setSeverityFilter] = useState<IncidentSeverity | 'ALL'>('ALL');
  const [statusFilter, setStatusFilter] = useState<IncidentStatus | 'ALL'>('ALL');
  const [cameraFilter, setCameraFilter] = useState<string>('ALL');
  const [dateRange, setDateRange] = useState<'all' | '24h' | '7d' | '30d'>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [page, setPage] = useState(1);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const filtered = useMemo(() => {
    const now = Date.now();
    const cutoffMs =
      dateRange === '24h'
        ? 24 * 60 * 60 * 1000
        : dateRange === '7d'
        ? 7 * 24 * 60 * 60 * 1000
        : dateRange === '30d'
        ? 30 * 24 * 60 * 60 * 1000
        : null;

    return incidents.filter((inc) => {
      if (severityFilter !== 'ALL' && inc.severity !== severityFilter) return false;
      if (statusFilter !== 'ALL' && inc.status !== statusFilter) return false;
      if (cameraFilter !== 'ALL' && inc.camera_id !== cameraFilter) return false;
      if (cutoffMs !== null) {
        const ts = new Date(inc.timestamp_start).getTime();
        if (!Number.isNaN(ts) && now - ts > cutoffMs) return false;
      }
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase();
        const readable = formatReadableEventTitle(inc.title || inc.event_type).toLowerCase();
        return (
          readable.includes(q) ||
          inc.title.toLowerCase().includes(q) ||
          inc.camera_id.toLowerCase().includes(q) ||
          (inc.zone_id || inc.location_name || '').toLowerCase().includes(q) ||
          (inc.event_id || inc.incident_id).toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [incidents, severityFilter, statusFilter, cameraFilter, dateRange, searchQuery]);

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const pagedRows = useMemo(() => {
    const start = (safePage - 1) * PAGE_SIZE;
    return filtered.slice(start, start + PAGE_SIZE);
  }, [filtered, safePage]);

  const hasFilters =
    severityFilter !== 'ALL' ||
    statusFilter !== 'ALL' ||
    cameraFilter !== 'ALL' ||
    dateRange !== 'all' ||
    searchQuery.trim() !== '';

  const clearFilters = () => {
    setSeverityFilter('ALL');
    setStatusFilter('ALL');
    setCameraFilter('ALL');
    setDateRange('all');
    setSearchQuery('');
    setPage(1);
  };

  const handleCopyId = (id: string) => {
    void navigator.clipboard.writeText(id);
    setCopiedId(id);
    window.setTimeout(() => setCopiedId((c) => (c === id ? null : c)), 1500);
  };

  const exportCsv = () => {
    const header = [
      'incident_id',
      'event_id',
      'event_type',
      'title',
      'severity',
      'threat_score',
      'confidence',
      'human_review_required',
      'camera_id',
      'zone_id',
      'status',
      'timestamp_start',
      'evidence_uri',
    ];
    const rows = filtered.map((inc) =>
      [
        inc.incident_id,
        inc.event_id,
        inc.event_type,
        `"${(inc.title || '').replace(/"/g, '""')}"`,
        inc.severity,
        inc.threat_score ?? '',
        inc.confidence,
        Boolean(inc.human_review_required),
        inc.camera_id,
        `"${(inc.zone_id || inc.location_name || '').replace(/"/g, '""')}"`,
        inc.status,
        inc.timestamp_start,
        `"${(inc.evidence_uri || '').replace(/"/g, '""')}"`,
      ].join(',')
    );
    const csv = [header.join(','), ...rows].join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `drishti-incident-report-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const exportJson = () => {
    const payload = {
      generated_at: new Date().toISOString(),
      total_cameras: cameras.length,
      total_incidents: filtered.length,
      incidents: filtered,
      audit_logs: auditLogs,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `drishti-incident-report-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const highCritCount = filtered.filter(
    (i) => i.severity === 'critical' || i.severity === 'high'
  ).length;
  const awaitingReviewCount = filtered.filter(
    (i) => i.status === 'open' || i.human_review_required
  ).length;
  const activeCamCount = cameras.filter((c) => c.stream_status === 'online').length;

  return (
    <div className="w-full flex flex-col gap-5">
      {/* Page Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-[24px] sm:text-[26px] font-semibold text-[#101828]">
            Incident reports
          </h1>
          <p className="text-[14px] text-[#475467] mt-0.5">
            Review incident records, assess security activity and export reports.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={exportJson}
            disabled={filtered.length === 0}
            className="h-9 inline-flex items-center gap-1.5 px-3.5 rounded-[8px] border border-[#E4E7EC] bg-white hover:bg-[#F7F9FC] disabled:opacity-40 text-[#344054] text-[13px] font-medium transition-colors cursor-pointer"
          >
            <Download className="w-4 h-4" />
            Export JSON
          </button>
          <button
            type="button"
            onClick={exportCsv}
            disabled={filtered.length === 0}
            className="h-9 inline-flex items-center gap-1.5 px-4 rounded-[8px] bg-[#175CD3] hover:bg-[#1849A9] disabled:opacity-40 text-white text-[13px] font-medium transition-colors cursor-pointer"
          >
            <Download className="w-4 h-4" />
            Export CSV
          </button>
        </div>
      </div>

      {/* Summary Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="p-5 bg-white border border-[#E4E7EC] rounded-[12px]">
          <div className="text-[13px] font-medium text-[#475467]">Total incidents</div>
          <div className="text-[28px] font-semibold text-[#101828] mt-1 sa-tabular">
            {filtered.length}
          </div>
          <div className="text-[12px] text-[#667085] mt-1">Matching current filters</div>
        </div>

        <div className="p-5 bg-white border border-[#E4E7EC] rounded-[12px]">
          <div className="text-[13px] font-medium text-[#475467]">High and critical severity</div>
          <div
            className={`text-[28px] font-semibold mt-1 sa-tabular ${
              highCritCount > 0 ? 'text-[#B42318]' : 'text-[#101828]'
            }`}
          >
            {highCritCount}
          </div>
          <div className="text-[12px] text-[#667085] mt-1">Priority security events</div>
        </div>

        <div className="p-5 bg-white border border-[#E4E7EC] rounded-[12px]">
          <div className="text-[13px] font-medium text-[#475467]">Awaiting review</div>
          <div
            className={`text-[28px] font-semibold mt-1 sa-tabular ${
              awaitingReviewCount > 0 ? 'text-[#B54708]' : 'text-[#101828]'
            }`}
          >
            {awaitingReviewCount}
          </div>
          <div className="text-[12px] text-[#667085] mt-1">Open or pending verification</div>
        </div>

        <div className="p-5 bg-white border border-[#E4E7EC] rounded-[12px]">
          <div className="text-[13px] font-medium text-[#475467]">Active cameras</div>
          <div className="text-[28px] font-semibold text-[#175CD3] mt-1 sa-tabular">
            {activeCamCount}
          </div>
          <div className="text-[12px] text-[#667085] mt-1">
            Of {cameras.length} registered
          </div>
        </div>
      </div>

      {/* Filter Toolbar + Table */}
      <div className="bg-white border border-[#E4E7EC] rounded-[12px] overflow-hidden">
        <div className="p-4 border-b border-[#E4E7EC] bg-[#F9FAFB] flex flex-wrap items-center gap-3">
          <div className="relative flex-1 min-w-[220px]">
            <Search className="w-4 h-4 text-[#667085] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => {
                setSearchQuery(e.target.value);
                setPage(1);
              }}
              placeholder="Search by incident, ID, camera, or zone…"
              className="w-full h-9 bg-white border border-[#D0D5DD] focus:border-[#175CD3] rounded-[8px] pl-9 pr-8 text-[13px] text-[#101828] placeholder:text-[#98A2B3] focus:outline-none"
            />
            {searchQuery && (
              <button
                type="button"
                onClick={() => {
                  setSearchQuery('');
                  setPage(1);
                }}
                aria-label="Clear search"
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[#667085] hover:text-[#101828] cursor-pointer"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
          </div>

          <select
            value={dateRange}
            onChange={(e) => {
              setDateRange(e.target.value as 'all' | '24h' | '7d' | '30d');
              setPage(1);
            }}
            aria-label="Filter by date range"
            className="h-9 px-3 rounded-[8px] border border-[#D0D5DD] bg-white text-[13px] text-[#344054]"
          >
            <option value="all">All dates</option>
            <option value="24h">Last 24 hours</option>
            <option value="7d">Last 7 days</option>
            <option value="30d">Last 30 days</option>
          </select>

          <select
            value={severityFilter}
            onChange={(e) => {
              setSeverityFilter(e.target.value as IncidentSeverity | 'ALL');
              setPage(1);
            }}
            aria-label="Filter by severity"
            className="h-9 px-3 rounded-[8px] border border-[#D0D5DD] bg-white text-[13px] text-[#344054]"
          >
            <option value="ALL">All severities</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>

          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value as IncidentStatus | 'ALL');
              setPage(1);
            }}
            aria-label="Filter by status"
            className="h-9 px-3 rounded-[8px] border border-[#D0D5DD] bg-white text-[13px] text-[#344054]"
          >
            <option value="ALL">All statuses</option>
            <option value="open">Awaiting review</option>
            <option value="acknowledged">Acknowledged</option>
            <option value="investigating">Investigating</option>
            <option value="review">In review</option>
            <option value="resolved">Resolved</option>
          </select>

          {cameras.length > 0 && (
            <select
              value={cameraFilter}
              onChange={(e) => {
                setCameraFilter(e.target.value);
                setPage(1);
              }}
              aria-label="Filter by camera"
              className="h-9 px-3 rounded-[8px] border border-[#D0D5DD] bg-white text-[13px] text-[#344054]"
            >
              <option value="ALL">All cameras</option>
              {cameras.map((c) => (
                <option key={c.camera_id} value={c.camera_id}>
                  {c.camera_name}
                </option>
              ))}
            </select>
          )}

          {hasFilters && (
            <button
              type="button"
              onClick={clearFilters}
              className="h-9 px-3 rounded-[8px] text-[13px] font-medium text-[#175CD3] hover:bg-[#EFF6FF] cursor-pointer"
            >
              Clear filters
            </button>
          )}
        </div>

        {incidentsError ? (
          <div className="py-12 flex flex-col items-center justify-center text-center gap-3 px-4">
            <AlertCircle className="w-6 h-6 text-[#B54708]" />
            <p className="text-[13px] text-[#475467] max-w-md">
              {authRequired
                ? 'Sign in to view and export incident reports.'
                : 'Unable to load incident reports right now.'}
            </p>
            <div className="flex items-center gap-2">
              {authRequired && (
                <button
                  type="button"
                  onClick={onOpenAuth}
                  className="h-8 inline-flex items-center gap-1.5 px-3 rounded-[6px] bg-[#175CD3] text-white text-[12px] font-medium cursor-pointer"
                >
                  <KeyRound className="w-3.5 h-3.5" />
                  Sign in
                </button>
              )}
              <button
                type="button"
                onClick={() => refreshData()}
                className="h-8 inline-flex items-center gap-1.5 px-3 rounded-[6px] border border-[#E4E7EC] bg-white text-[#344054] text-[12px] font-medium cursor-pointer"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                Retry
              </button>
            </div>
          </div>
        ) : isLoading && incidents.length === 0 ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse min-w-[820px]">
              <thead>
                <tr className="bg-[#F9FAFB] border-b border-[#E4E7EC] text-[12px] font-medium text-[#475467]">
                  <th className="py-3 px-4">Incident</th>
                  <th className="py-3 px-4">Event ID</th>
                  <th className="py-3 px-4">Camera</th>
                  <th className="py-3 px-4">Zone</th>
                  <th className="py-3 px-4">Severity</th>
                  <th className="py-3 px-4">Threat score</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4">Detected at</th>
                </tr>
              </thead>
              <tbody>
                <SkeletonTableRows rows={6} cols={8} />
              </tbody>
            </table>
          </div>
        ) : filtered.length === 0 ? (
          <div className="py-12 text-center text-[13px] text-[#667085]">
            No incident records match the selected filters.
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse min-w-[820px]">
                <thead className="sticky top-0 bg-[#E8EFF7] z-10">
                  <tr className="border-b border-[#D9E2EC] text-[13px] font-semibold text-[#10365B]">
                    <th className="py-3 px-4">Incident</th>
                    <th className="py-3 px-4">Event ID</th>
                    <th className="py-3 px-4">Camera</th>
                    <th className="py-3 px-4">Zone</th>
                    <th className="py-3 px-4">Severity</th>
                    <th className="py-3 px-4">Threat score</th>
                    <th className="py-3 px-4">Status</th>
                    <th className="py-3 px-4">Detected at</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E4E7EC] text-[13px]">
                  {pagedRows.map((inc) => {
                    const rowId = inc.event_id || inc.incident_id;
                    return (
                      <tr key={rowId} className="hover:bg-[#F7F9FC] transition-colors">
                        <td className="py-3 px-4 font-medium text-[#101828]">
                          {formatReadableEventTitle(inc.title || inc.event_type)}
                        </td>
                        <td className="py-3 px-4">
                          <div className="inline-flex items-center gap-1.5 font-mono text-[12px] text-[#475467]">
                            <span className="max-w-[130px] truncate">{rowId}</span>
                            <button
                              type="button"
                              onClick={() => handleCopyId(rowId)}
                              aria-label={`Copy ${rowId}`}
                              className="p-0.5 text-[#667085] hover:text-[#101828] cursor-pointer"
                            >
                              {copiedId === rowId ? (
                                <Check className="w-3.5 h-3.5 text-[#067647]" />
                              ) : (
                                <Copy className="w-3.5 h-3.5" />
                              )}
                            </button>
                          </div>
                        </td>
                        <td className="py-3 px-4 font-mono text-[12px] text-[#475467]">
                          {inc.camera_id}
                        </td>
                        <td className="py-3 px-4 text-[#475467]">
                          {inc.zone_id || inc.location_name || 'Monitored zone'}
                        </td>
                        <td className="py-3 px-4">
                          <SeverityBadge severity={inc.severity} />
                        </td>
                        <td className="py-3 px-4 font-semibold sa-tabular text-[#101828]">
                          {inc.threat_score !== null ? `${inc.threat_score}/100` : 'Pending'}
                        </td>
                        <td className="py-3 px-4">
                          <IncidentStatusBadge status={inc.status} />
                        </td>
                        <td className="py-3 px-4 text-[#475467] sa-tabular whitespace-nowrap">
                          {new Date(inc.timestamp_start).toLocaleString(undefined, {
                            dateStyle: 'medium',
                            timeStyle: 'short',
                          })}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {totalPages > 1 && (
              <div className="px-5 py-3 border-t border-[#E4E7EC] bg-[#F9FAFB] flex items-center justify-between">
                <span className="text-[12px] text-[#667085] sa-tabular">
                  Page {safePage} of {totalPages} ({filtered.length} records)
                </span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={safePage <= 1}
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                    className="h-8 px-3 rounded-[6px] border border-[#E4E7EC] bg-white hover:bg-[#F7F9FC] disabled:opacity-40 text-[12px] font-medium text-[#344054] cursor-pointer"
                  >
                    Previous
                  </button>
                  <button
                    type="button"
                    disabled={safePage >= totalPages}
                    onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                    className="h-8 px-3 rounded-[6px] border border-[#E4E7EC] bg-white hover:bg-[#F7F9FC] disabled:opacity-40 text-[12px] font-medium text-[#344054] cursor-pointer"
                  >
                    Next
                  </button>
                </div>
              </div>
            )}
          </>
        )}
      </div>

      {/* Audit Logs Section */}
      {auditLogsAvailable && (
        <div className="bg-white border border-[#E4E7EC] rounded-[12px] overflow-hidden">
          <div className="px-5 py-4 border-b border-[#E4E7EC] flex items-center justify-between">
            <div>
              <h3 className="text-[16px] font-semibold text-[#101828]">Audit log records</h3>
              <p className="text-[12px] text-[#667085]">
                Recorded operator and system actions included in JSON exports.
              </p>
            </div>
            <span className="text-[12px] font-medium text-[#475467] sa-tabular">
              {auditLogs.length} entries
            </span>
          </div>

          {auditLogs.length === 0 ? (
            <p className="py-8 text-center text-[13px] text-[#667085]">
              No audit log entries recorded yet.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse min-w-[680px]">
                <thead>
                  <tr className="bg-[#E8EFF7] border-b border-[#D9E2EC] text-[13px] font-semibold text-[#10365B]">
                    <th className="py-2.5 px-4">Actor</th>
                    <th className="py-2.5 px-4">Action</th>
                    <th className="py-2.5 px-4">Resource</th>
                    <th className="py-2.5 px-4">Outcome</th>
                    <th className="py-2.5 px-4">Timestamp</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E4E7EC] text-[13px]">
                  {auditLogs.slice(0, 20).map((log) => (
                    <tr key={log.id} className="hover:bg-[#F7F9FC]">
                      <td className="py-2.5 px-4 text-[#101828]">
                        {log.actor_sub}{' '}
                        <span className="text-[#667085] text-[12px]">({log.actor_role})</span>
                      </td>
                      <td className="py-2.5 px-4 font-mono text-[12px] text-[#344054]">
                        {log.action}
                      </td>
                      <td className="py-2.5 px-4 font-mono text-[12px] text-[#475467]">
                        {log.resource_type}:{log.resource_id}
                      </td>
                      <td className="py-2.5 px-4 text-[#344054] capitalize">{log.outcome}</td>
                      <td className="py-2.5 px-4 text-[#475467] sa-tabular">
                        {new Date(log.created_at).toLocaleString()}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
