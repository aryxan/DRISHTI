import React from 'react';
import { AlertTriangle, RefreshCw, AlertOctagon } from 'lucide-react';
import { useIntelligence } from '../context/IntelligenceContext';

export const ErrorBanner: React.FC<{ message: string; onRetry?: () => void }> = ({ message, onRetry }) => (
  <div className="bg-rose-50 border border-rose-200 rounded-2xl p-4 flex items-center justify-between text-rose-900 font-mono text-xs shadow-2xs my-2">
    <div className="flex items-center gap-3">
      <AlertOctagon className="h-5 w-5 text-rose-600 shrink-0" />
      <div>
        <span className="font-bold block text-rose-950">SYSTEM TELEMETRY ERROR</span>
        <span className="text-rose-700">{message}</span>
      </div>
    </div>
    {onRetry && (
      <button
        onClick={onRetry}
        className="px-3 py-1.5 rounded-xl bg-rose-600 hover:bg-rose-700 text-xs font-semibold text-white transition flex items-center gap-1.5 cursor-pointer shadow-xs"
      >
        <RefreshCw className="h-3.5 w-3.5" /> RETRY
      </button>
    )}
  </div>
);

export const StaleAnalysisBanner: React.FC = () => {
  const { isStale, staleReason, selectedIncidentId, refreshAnalysis, isDetailLoading } = useIntelligence();

  if (!isStale || !selectedIncidentId) return null;

  return (
    <div className="bg-amber-50 border border-amber-200 rounded-2xl p-3.5 flex items-center justify-between text-amber-900 font-mono text-xs my-2 shadow-2xs">
      <div className="flex items-center gap-2.5">
        <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0 animate-bounce" />
        <div>
          <span className="font-bold block text-amber-950">STALE AI ANALYSIS DETECTED</span>
          <span className="text-[11px] text-amber-800 font-sans">
            {staleReason || 'Incident state transitioned. Current AI summary may be outdated.'}
          </span>
        </div>
      </div>
      <button
        disabled={isDetailLoading}
        onClick={() => refreshAnalysis(selectedIncidentId)}
        className="px-3 py-1.5 rounded-xl bg-amber-600 hover:bg-amber-700 text-xs font-semibold text-white transition flex items-center gap-1.5 disabled:opacity-50 cursor-pointer shadow-xs"
      >
        <RefreshCw className={`h-3.5 w-3.5 ${isDetailLoading ? 'animate-spin' : ''}`} />
        <span>RE-RUN AI ENGINE</span>
      </button>
    </div>
  );
};

export const LoadingSkeleton: React.FC = () => (
  <div className="space-y-4 animate-pulse p-4">
    <div className="h-12 bg-slate-200 rounded-2xl w-full" />
    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
      <div className="h-48 bg-slate-200/80 rounded-2xl" />
      <div className="h-48 bg-slate-200/80 rounded-2xl" />
    </div>
    <div className="h-64 bg-slate-200/60 rounded-2xl" />
  </div>
);
