import React from 'react';
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Info,
  ShieldAlert,
} from 'lucide-react';
import type { IncidentSeverity, IncidentStatus } from '../../types/incident';

export const SeverityBadge: React.FC<{
  severity: IncidentSeverity | string;
  size?: 'sm' | 'md';
}> = ({ severity, size = 'sm' }) => {
  const sev = (severity || 'medium').toLowerCase();
  const base =
    size === 'md'
      ? 'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-[12px] font-medium'
      : 'inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[11px] font-medium';

  if (sev === 'critical') {
    return (
      <span className={`${base} bg-slate-100 border-slate-300 text-slate-800`}>
        <ShieldAlert className="w-3 h-3 shrink-0" />
        Critical
      </span>
    );
  }
  if (sev === 'high') {
    return (
      <span className={`${base} severity-badge-high bg-slate-100/80 border-slate-200 text-slate-700`}>
        <AlertTriangle className="w-3 h-3 shrink-0" />
        High
      </span>
    );
  }
  if (sev === 'medium') {
    return (
      <span className={`${base} bg-[#F8FAFC] border-slate-200 text-slate-600`}>
        Medium
      </span>
    );
  }
  return (
    <span className={`${base} bg-[#F8FAFC] border-[#E4E7EC] text-slate-500`}>
      <Info className="w-3 h-3 shrink-0" />
      Low
    </span>
  );
};

export const IncidentStatusBadge: React.FC<{
  status: IncidentStatus | string;
  size?: 'sm' | 'md';
}> = ({ status, size = 'sm' }) => {
  const st = (status || 'open').toLowerCase();
  const base =
    size === 'md'
      ? 'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-[12px] font-medium'
      : 'inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[11px] font-medium';

  if (st === 'open') {
    return (
      <span className={`${base} bg-[#F3F6FA] border-[#D9E2EC] text-[#465E73]`}>
        <Clock className="w-3 h-3 shrink-0" />
        Open
      </span>
    );
  }
  if (st === 'investigating') {
    return (
      <span className={`${base} bg-[#F3F6FA] border-[#D9E2EC] text-[#465E73]`}>
        <Clock className="w-3 h-3 shrink-0" />
        Investigating
      </span>
    );
  }
  if (st === 'acknowledged') {
    return (
      <span className={`${base} bg-[#F3F6FA] border-[#D9E2EC] text-[#465E73]`}>
        <AlertCircle className="w-3 h-3 shrink-0" />
        Acknowledged
      </span>
    );
  }
  if (st === 'resolved') {
    return (
      <span className={`${base} bg-[#F8FAFC] border-[#D9E2EC] text-[#334E68]`}>
        <CheckCircle2 className="w-3 h-3 shrink-0" />
        Resolved
      </span>
    );
  }
  return (
    <span className={`${base} bg-[#F9FAFB] border-[#E4E7EC] text-[#667085] capitalize`}>
      {status}
    </span>
  );
};

export const SkeletonBlock: React.FC<{ className?: string }> = ({ className = '' }) => (
  <div className={`animate-pulse rounded-[6px] bg-[#E4E7EC]/70 ${className}`} />
);

export const SkeletonKpiCard: React.FC = () => (
  <div className="bg-white border border-[#E4E7EC] rounded-[12px] p-5 space-y-3">
    <div className="flex items-center justify-between">
      <SkeletonBlock className="h-3.5 w-24" />
      <SkeletonBlock className="h-8 w-8 rounded-[8px]" />
    </div>
    <SkeletonBlock className="h-7 w-16" />
    <SkeletonBlock className="h-3 w-32" />
  </div>
);

export const SkeletonTableRows: React.FC<{ rows?: number; cols?: number }> = ({
  rows = 5,
  cols = 6,
}) => (
  <>
    {Array.from({ length: rows }).map((_, r) => (
      <tr key={r} className="border-b border-[#E4E7EC]">
        {Array.from({ length: cols }).map((__, c) => (
          <td key={c} className="py-3.5 px-4">
            <SkeletonBlock className={`h-4 ${c === 0 ? 'w-36' : 'w-20'}`} />
          </td>
        ))}
      </tr>
    ))}
  </>
);
