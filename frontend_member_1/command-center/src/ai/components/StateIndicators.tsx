import React from 'react';
import { AlertTriangle, RefreshCw, AlertOctagon } from 'lucide-react';
import { useIntelligence } from '../context/IntelligenceContext';
import { SkeletonKpiCard, SkeletonBlock } from './ui/CommandPrimitives';

export const ErrorBanner: React.FC<{ message: string; onRetry?: () => void }> = ({ message, onRetry }) => (
  <div className="bg-[#FEF3F2] border border-[#FECDCA] rounded-[12px] p-4 flex flex-wrap items-center justify-between gap-3 text-[#B42318] text-[13px]">
    <div className="flex items-center gap-3">
      <AlertOctagon className="h-5 w-5 text-[#B42318] shrink-0" />
      <div>
        <span className="font-semibold block text-[#101828]">System Telemetry Error</span>
        <span className="text-[12px] text-[#B42318]">{message}</span>
      </div>
    </div>
    {onRetry && (
      <button
        type="button"
        onClick={onRetry}
        className="h-9 px-3.5 rounded-[8px] bg-[#B42318] hover:opacity-90 text-[13px] font-medium text-white transition flex items-center gap-1.5 cursor-pointer"
      >
        <RefreshCw className="h-3.5 w-3.5" /> Retry
      </button>
    )}
  </div>
);

export const StaleAnalysisBanner: React.FC = () => {
  const { isStale, staleReason, selectedIncidentId, refreshAnalysis, isDetailLoading } = useIntelligence();

  if (!isStale || !selectedIncidentId) return null;

  return (
    <div className="bg-[#FFF8E9] border border-[#EBC47D] border-l-4 border-l-[#D97706] rounded-[8px] px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-[#784009] text-[13px]">
      <div className="flex items-center gap-2.5">
        <AlertTriangle className="h-4 w-4 text-[#D97706] shrink-0" />
        <div>
          <span className="font-semibold block">STALE AI ANALYSIS DETECTED</span>
          <span className="text-[12px]">
            {staleReason || 'Incident state transitioned. Current AI summary may be outdated.'}
          </span>
        </div>
      </div>
      <button
        type="button"
        disabled={isDetailLoading}
        onClick={() => refreshAnalysis(selectedIncidentId)}
        className="h-8 px-3.5 rounded-[6px] bg-white border border-[#BFCDDC] hover:bg-[#F3F6FA] text-[13px] font-medium text-[#10365B] transition flex items-center gap-1.5 disabled:opacity-50 cursor-pointer"
      >
        <RefreshCw className={`h-3.5 w-3.5 ${isDetailLoading ? 'animate-spin' : ''}`} />
        <span>RE-RUN AI ENGINE</span>
      </button>
    </div>
  );
};

export const LoadingSkeleton: React.FC = () => (
  <div className="space-y-4">
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
      <SkeletonKpiCard />
      <SkeletonKpiCard />
      <SkeletonKpiCard />
      <SkeletonKpiCard />
    </div>
    <SkeletonBlock className="h-64 w-full rounded-[12px]" />
  </div>
);
