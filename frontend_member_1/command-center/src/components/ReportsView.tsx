import React, { useMemo, useState } from 'react';
import { useCommandCenter } from '../context/CommandCenterContext';
import type { IncidentSeverity } from '../types/incident';
import {
  AlertCircle,
  Download,
  FileText,
  KeyRound,
  RefreshCw,
  ShieldCheck,
} from 'lucide-react';

interface ReportsViewProps {
  onOpenAuth: () => void;
}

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

  const filtered = useMemo(() => {
    if (severityFilter === 'ALL') return incidents;
    return incidents.filter((i) => i.severity === severityFilter);
  }, [incidents, severityFilter]);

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

  return (
    <div className="max-w-6xl mx-auto w-full flex flex-col gap-4">
      <div className="bg-white border border-slate-200 rounded-2xl p-5 shadow-xs flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-base font-bold text-[#0F172A] font-heading uppercase flex items-center gap-2">
            <FileText className="w-4 h-4 text-[#1D4ED8]" />
            Operational Incident &amp; Audit Reports
          </h3>
          <p className="text-xs text-slate-500 mt-0.5">
            Generated directly from live backend Neon-backed incidents ({filtered.length} records)
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={severityFilter}
            onChange={(e) => setSeverityFilter(e.target.value as IncidentSeverity | 'ALL')}
            className="px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white text-xs font-mono text-slate-800"
          >
            <option value="ALL">ALL SEVERITIES</option>
            <option value="critical">CRITICAL</option>
            <option value="high">HIGH</option>
            <option value="medium">MEDIUM</option>
            <option value="low">LOW</option>
          </select>

          <button
            type="button"
            onClick={exportCsv}
            disabled={filtered.length === 0}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#1D4ED8] hover:bg-[#1E40AF] disabled:opacity-40 text-white text-xs font-mono font-semibold cursor-pointer"
          >
            <Download className="w-3.5 h-3.5" />
            Export CSV
          </button>

          <button
            type="button"
            onClick={exportJson}
            disabled={filtered.length === 0}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 disabled:opacity-40 text-slate-800 text-xs font-mono font-semibold cursor-pointer"
          >
            <Download className="w-3.5 h-3.5" />
            Export JSON
          </button>
        </div>
      </div>

      {/* Summary Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div className="p-4 bg-white border border-slate-200 rounded-xl">
          <div className="text-[10px] font-mono text-slate-500">TOTAL INCIDENTS</div>
          <div className="text-xl font-black font-mono text-slate-900 mt-1">{filtered.length}</div>
        </div>
        <div className="p-4 bg-white border border-slate-200 rounded-xl">
          <div className="text-[10px] font-mono text-slate-500">CRITICAL / HIGH</div>
          <div className="text-xl font-black font-mono text-red-600 mt-1">
            {filtered.filter((i) => i.severity === 'critical' || i.severity === 'high').length}
          </div>
        </div>
        <div className="p-4 bg-white border border-slate-200 rounded-xl">
          <div className="text-[10px] font-mono text-slate-500">HUMAN REVIEW REQ</div>
          <div className="text-xl font-black font-mono text-purple-700 mt-1">
            {filtered.filter((i) => i.human_review_required).length}
          </div>
        </div>
        <div className="p-4 bg-white border border-slate-200 rounded-xl">
          <div className="text-[10px] font-mono text-slate-500">ACTIVE CAMERAS</div>
          <div className="text-xl font-black font-mono text-[#1D4ED8] mt-1">{cameras.length}</div>
        </div>
      </div>

      {/* Incidents Table */}
      <div className="bg-white border border-slate-200 rounded-2xl p-4 shadow-xs">
        {incidentsError ? (
          <div className="py-10 flex flex-col items-center justify-center text-center gap-3">
            <AlertCircle className="w-6 h-6 text-amber-600" />
            <p className="text-xs font-mono text-slate-700 max-w-md">{incidentsError}</p>
            <div className="flex items-center gap-2">
              {authRequired && (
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
        ) : filtered.length === 0 ? (
          <div className="py-10 text-center text-xs font-mono text-slate-500">
            {isLoading ? 'Loading live incident records...' : 'No incident records available for report.'}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse min-w-[700px]">
              <thead>
                <tr className="border-b border-slate-200 text-[11px] font-mono text-slate-500 uppercase">
                  <th className="py-2.5 px-3">Event ID</th>
                  <th className="py-2.5 px-3">Type / Title</th>
                  <th className="py-2.5 px-3">Camera / Zone</th>
                  <th className="py-2.5 px-3">Severity</th>
                  <th className="py-2.5 px-3">Threat</th>
                  <th className="py-2.5 px-3">Status</th>
                  <th className="py-2.5 px-3">Timestamp</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-xs">
                {filtered.map((inc) => (
                  <tr key={inc.event_id || inc.incident_id} className="hover:bg-slate-50">
                    <td className="py-2.5 px-3 font-mono font-semibold text-slate-700">
                      {inc.event_id || inc.incident_id}
                    </td>
                    <td className="py-2.5 px-3 font-medium text-slate-900">{inc.title}</td>
                    <td className="py-2.5 px-3 font-mono text-slate-600">
                      {inc.camera_id} ({inc.zone_id || inc.location_name})
                    </td>
                    <td className="py-2.5 px-3 font-mono uppercase">{inc.severity}</td>
                    <td className="py-2.5 px-3 font-mono font-bold">
                      {inc.threat_score !== null ? inc.threat_score : 'N/A'}
                    </td>
                    <td className="py-2.5 px-3 font-mono capitalize">{inc.status}</td>
                    <td className="py-2.5 px-3 font-mono text-slate-500">
                      {new Date(inc.timestamp_start).toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Audit Logs Section */}
      <div className="bg-white border border-slate-200 rounded-2xl p-4 shadow-xs">
        <div className="flex items-center justify-between pb-3 mb-2 border-b border-slate-100">
          <h4 className="text-xs font-bold font-mono text-slate-800 uppercase flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-[#1D4ED8]" />
            Security Audit Logs (`audit_logs`)
          </h4>
          <span className="text-[11px] font-mono text-slate-500">
            {auditLogsAvailable ? `${auditLogs.length} entries` : 'Endpoint not exposed (GET /api/v1/audit-logs)'}
          </span>
        </div>

        {!auditLogsAvailable ? (
          <p className="py-4 text-center text-xs font-mono text-slate-500">
            Backend `GET /api/v1/audit-logs` is not exposed yet; audit entries will appear here automatically once enabled.
          </p>
        ) : auditLogs.length === 0 ? (
          <p className="py-4 text-center text-xs font-mono text-slate-500">
            No audit log entries recorded yet.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse min-w-[640px]">
              <thead>
                <tr className="border-b border-slate-200 text-[11px] font-mono text-slate-500 uppercase">
                  <th className="py-2 px-3">Actor</th>
                  <th className="py-2 px-3">Action</th>
                  <th className="py-2 px-3">Resource</th>
                  <th className="py-2 px-3">Outcome</th>
                  <th className="py-2 px-3">Created At</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-xs">
                {auditLogs.map((log) => (
                  <tr key={log.id} className="hover:bg-slate-50">
                    <td className="py-2 px-3 font-mono text-slate-700">
                      {log.actor_sub} ({log.actor_role})
                    </td>
                    <td className="py-2 px-3 font-mono font-semibold">{log.action}</td>
                    <td className="py-2 px-3 font-mono text-slate-600">
                      {log.resource_type}:{log.resource_id}
                    </td>
                    <td className="py-2 px-3 font-mono uppercase">{log.outcome}</td>
                    <td className="py-2 px-3 font-mono text-slate-500">
                      {new Date(log.created_at).toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
};
