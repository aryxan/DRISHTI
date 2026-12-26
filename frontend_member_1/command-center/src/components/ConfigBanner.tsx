import React, { useState } from 'react';
import { getConfigChecks } from '../config/env';
import { AlertTriangle, CheckCircle2, KeyRound, Settings2, X } from 'lucide-react';

interface ConfigBannerProps {
  onOpenAuth: () => void;
}

export const ConfigBanner: React.FC<ConfigBannerProps> = ({ onOpenAuth }) => {
  const [dismissed, setDismissed] = useState(false);
  const [expanded, setExpanded] = useState(false);

  const checks = getConfigChecks();
  const missingCount = checks.filter((c) => c.status === 'missing').length;

  if (dismissed) return null;

  return (
    <div className="bg-white border border-slate-200 rounded-xl px-4 py-2.5 shadow-2xs flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-2">
          {missingCount > 0 ? (
            <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" />
          ) : (
            <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
          )}
          <span className="font-mono font-semibold text-slate-800">
            ENV CONFIG:{' '}
            {missingCount > 0
              ? `${checks.length - missingCount}/${checks.length} ready (${missingCount} optional missing: Bearer JWT)`
              : `All ${checks.length} endpoints configured`}
          </span>
        </div>

        <div className="flex items-center gap-2">
          {missingCount > 0 && (
            <button
              type="button"
              onClick={onOpenAuth}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-md bg-[#1D4ED8] hover:bg-[#1E40AF] text-white text-[11px] font-mono font-semibold cursor-pointer"
            >
              <KeyRound className="w-3 h-3" />
              Set JWT
            </button>
          )}
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-slate-200 bg-slate-50 hover:bg-slate-100 text-slate-700 text-[11px] font-mono cursor-pointer"
          >
            <Settings2 className="w-3 h-3" />
            {expanded ? 'Hide Details' : 'Inspect Config'}
          </button>
          <button
            type="button"
            onClick={() => setDismissed(true)}
            title="Dismiss config banner"
            className="p-1 rounded text-slate-400 hover:text-slate-700 cursor-pointer"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {expanded && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2 pt-2 border-t border-slate-100">
          {checks.map((item) => (
            <div
              key={item.key}
              className="p-2 rounded-lg bg-[#F8FAFC] border border-slate-200 text-[11px] font-mono"
            >
              <div className="flex items-center justify-between gap-1">
                <span className="font-bold text-slate-800 truncate">{item.label}</span>
                <span
                  className={`px-1.5 py-0.5 rounded text-[9px] uppercase font-bold ${
                    item.status === 'configured'
                      ? 'bg-emerald-100 text-emerald-800'
                      : item.status === 'defaulted'
                      ? 'bg-blue-100 text-blue-800'
                      : 'bg-amber-100 text-amber-800'
                  }`}
                >
                  {item.status}
                </span>
              </div>
              <div className="text-[10px] text-slate-500 truncate mt-1" title={item.detail}>
                {item.detail}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
