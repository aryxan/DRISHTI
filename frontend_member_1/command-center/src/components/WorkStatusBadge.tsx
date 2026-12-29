import React from 'react';
import { Briefcase, Calendar, Clock } from 'lucide-react';
import type { AvailabilityStatus } from '../types/auth';

export interface WorkStatusMeta {
  value: AvailabilityStatus;
  label: string;
  description: string;
  icon: typeof Briefcase;
  selectedCardClass: string;
  badgeClass: string;
  iconColorClass: string;
}

export const WORK_STATUS_OPTIONS: WorkStatusMeta[] = [
  {
    value: 'at_work',
    label: 'On duty',
    description: 'Currently working and available',
    icon: Briefcase,
    selectedCardClass: 'bg-[#ECFDF3] border-[#75E0A7] text-[#067647]',
    badgeClass: 'bg-[#ECFDF3] border-[#ABEFC6] text-[#067647]',
    iconColorClass: 'text-[#067647]',
  },
  {
    value: 'away',
    label: 'Away',
    description: 'Temporarily unavailable',
    icon: Clock,
    selectedCardClass: 'bg-[#FFFAEB] border-[#FEC84B] text-[#B54708]',
    badgeClass: 'bg-[#FFFAEB] border-[#FEDF89] text-[#B54708]',
    iconColorClass: 'text-[#B54708]',
  },
  {
    value: 'holiday',
    label: 'On leave',
    description: 'Away from work on leave',
    icon: Calendar,
    selectedCardClass: 'bg-[#EFF6FF] border-[#84ADFF] text-[#175CD3]',
    badgeClass: 'bg-[#EFF6FF] border-[#B2DDFF] text-[#175CD3]',
    iconColorClass: 'text-[#175CD3]',
  },
];

export function getWorkStatusMeta(status?: string | null): WorkStatusMeta {
  if (status === 'away') return WORK_STATUS_OPTIONS[1];
  if (status === 'holiday') return WORK_STATUS_OPTIONS[2];
  return WORK_STATUS_OPTIONS[0];
}

export function formatRoleLabel(role?: string | null): string {
  const normalized = (role || '').trim().toUpperCase();
  switch (normalized) {
    case 'ADMIN':
      return 'Administrator';
    case 'SECURITY_AUDITOR':
      return 'Security Auditor';
    case 'OPERATOR':
      return 'Operator';
    case 'ANALYST':
      return 'AI Analyst';
    case 'VIEWER':
      return 'Viewer';
    default:
      return role ? role.charAt(0).toUpperCase() + role.slice(1).toLowerCase() : 'User';
  }
}

interface WorkStatusBadgeProps {
  status?: string | null;
  size?: 'sm' | 'md';
  showIcon?: boolean;
  className?: string;
}

export const WorkStatusBadge: React.FC<WorkStatusBadgeProps> = ({
  status,
  size = 'sm',
  showIcon = true,
  className = '',
}) => {
  const meta = getWorkStatusMeta(status);
  const Icon = meta.icon;

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border font-medium ${
        size === 'md' ? 'px-2.5 py-1 text-[12px]' : 'px-2 py-0.5 text-[11px]'
      } ${meta.badgeClass} ${className}`}
    >
      {showIcon && <Icon className={size === 'md' ? 'w-3.5 h-3.5 shrink-0' : 'w-3 h-3 shrink-0'} />}
      <span>{meta.label}</span>
    </span>
  );
};
