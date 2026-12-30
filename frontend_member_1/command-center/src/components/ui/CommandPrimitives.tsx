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
      <span className={`${base} bg-[#FEF3F2] border-[#FECDCA] text-[#B42318]`}>
        <ShieldAlert className="w-3 h-3 shrink-0" />
        Critical
      </span>
    );
  }
  if (sev === 'high') {
    return (
      <span className={`${base} bg-[#FFF6ED] border-[#F9DBAF] text-[#C4320A]`}>
        <AlertTriangle className="w-3 h-3 shrink-0" />
        High
      </span>
    );
  }
  if (sev === 'medium') {
    return (
      <span className={`${base} bg-[#FFFAEB] border-[#FEDF89] text-[#B54708]`}>
        <AlertCircle className="w-3 h-3 shrink-0" />
        Medium
      </span>
    );
  }
  return (
    <span className={`${base} bg-[#F8FAFC] border-[#E4E7EC] text-[#475467]`}>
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
      <span className={`${base} bg-[#EFF6FF] border-[#B2DDFF] text-[#175CD3]`}>
        <Clock className="w-3 h-3 shrink-0" />
        Awaiting review
      </span>
    );
  }
  if (st === 'acknowledged') {
    return (
      <span className={`${base} bg-[#FFFAEB] border-[#FEDF89] text-[#B54708]`}>
        <AlertCircle className="w-3 h-3 shrink-0" />
        Acknowledged
      </span>
    );
  }
  if (st === 'resolved') {
    return (
      <span className={`${base} bg-[#ECFDF3] border-[#ABEFC6] text-[#067647]`}>
        <CheckCircle2 className="w-3 h-3 shrink-0" />
        Resolved
      </span>
    );
  }
  return (
    <span className={`${base} bg-[#F9FAFB] border-[#E4E7EC] text-[#667085]`}>
      Dismissed
    </span>
  );
};

export function formatReadableEventTitle(rawTitleOrType: string): string {
  const raw = (rawTitleOrType || '').trim();
  if (!raw) return 'Security event detected';

  const normalized = raw.toLowerCase().replace(/[_-]+/g, ' ').trim();
  const map: Record<string, string> = {
    'zone loitering': 'Loitering detected',
    'loitering': 'Loitering detected',
    'perimeter breach': 'Perimeter breach detected',
    'intrusion': 'Intrusion detected',
    'abandoned object': 'Unattended object detected',
    'unattended object': 'Unattended object detected',
    'weapon detected': 'Potential weapon detected',
    'crowd gathering': 'Crowd gathering detected',
    'tailgating': 'Tailgating detected',
    'tampering': 'Camera tampering detected',
    'camera offline': 'Camera offline',
  };
  if (map[normalized]) return map[normalized];

  // Convert ALL CAPS titles like "ZONE LOITERING" into sentence case
  if (raw === raw.toUpperCase() && raw.length > 3) {
    const clean = normalized;
    return clean.charAt(0).toUpperCase() + clean.slice(1);
  }
  return raw;
}

export interface StructuredAiAssessment {
  summary: string;
  observedActivity: string | null;
  recommendedReview: string | null;
  missingInfo: string | null;
  rawText: string;
}

export function parseAiAssessment(rawText: string | null | undefined): StructuredAiAssessment | null {
  const text = (rawText || '').trim();
  if (!text) return null;

  let summary = '';
  let observedActivity: string | null = null;
  let recommendedReview: string | null = null;
  let missingInfo: string | null = null;

  const lines = text.split(/\n+/).map((l) => l.trim()).filter(Boolean);
  const remaining: string[] = [];

  for (const line of lines) {
    const lower = line.toLowerCase();
    if (lower.startsWith('summary:')) {
      summary = line.slice(8).trim();
    } else if (lower.startsWith('observed:') || lower.startsWith('observed activity:')) {
      observedActivity = line.replace(/^observed(?:\s+activity)?:\s*/i, '').trim();
    } else if (lower.startsWith('recommended:') || lower.startsWith('recommendation:')) {
      const cleaned = line
        .replace(/^recommended?(?:ation)?:\s*/i, '')
        .replace(/^recommend\s+human\s+verification[:.\s-]*/i, 'Review the associated footage to verify the event. ')
        .trim();
      recommendedReview = cleaned || 'Review the associated footage to verify the event.';
    } else if (lower.startsWith('missing:') || lower.startsWith('missing information:') || lower.startsWith('uncertainty:')) {
      missingInfo = line.replace(/^(?:missing(?:\s+information)?|uncertainty):\s*/i, '').trim();
    } else {
      remaining.push(line);
    }
  }

  if (!summary && remaining.length > 0) {
    summary = remaining[0];
    if (remaining.length > 1 && !observedActivity) {
      observedActivity = remaining.slice(1).join(' ');
    }
  }

  if (!summary) {
    summary = text;
  }

  // Clean up robotic double-recommend phrasing anywhere in summary
  summary = summary.replace(/Recommended:\s*Recommend\s+human\s+verification/gi, 'Review recommended');

  return {
    summary,
    observedActivity,
    recommendedReview,
    missingInfo,
    rawText: text,
  };
}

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
