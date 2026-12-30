import React, { useEffect, useRef, useState } from 'react';
import { APP_CONFIG } from '../config/env';
import { useIntelligence } from '../context/IntelligenceContext';
import { RefreshCw, Wifi, ChevronDown } from 'lucide-react';

export const ConnectionIndicator: React.FC = () => {
  const {
    wsConnectionState,
    health,
    incidents,
    isMockMode,
    toggleMockMode,
    reconnectAndRefresh,
  } = useIntelligence();

  const [isOpen, setIsOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setIsOpen(false);
      }
    };
    if (isOpen) document.addEventListener('mousedown', onOutside);
    return () => document.removeEventListener('mousedown', onOutside);
  }, [isOpen]);

  const statusMeta = (() => {
    if (isMockMode || wsConnectionState === 'SIMULATED') {
      return {
        label: 'Demo stream',
        dotClass: 'bg-[#175999]',
        pillClass: 'border-[#D9E2EC] bg-white text-[#175999]',
      };
    }
    if (wsConnectionState === 'OPEN') {
      return {
        label: 'Connected',
        dotClass: 'bg-[#087443]',
        pillClass: 'border-[#D9E2EC] bg-white text-[#087443]',
      };
    }
    if (wsConnectionState === 'CONNECTING') {
      return {
        label: 'Synchronising…',
        dotClass: 'bg-[#175999]',
        pillClass: 'border-[#D9E2EC] bg-white text-[#175999]',
      };
    }
    return {
      label: 'Connection interrupted',
      dotClass: 'bg-[#B42318]',
      pillClass: 'border-[#FECDCA] bg-[#FEF3F2] text-[#B42318]',
    };
  })();

  const backendStatusLabel =
    health?.status === 'healthy'
      ? 'Healthy'
      : health?.status === 'degraded'
      ? 'Degraded'
      : health?.status === 'disconnected'
      ? 'Unavailable'
      : 'Checking…';

  return (
    <div className="relative" ref={containerRef}>
      <button
        type="button"
        onClick={() => setIsOpen((prev) => !prev)}
        aria-expanded={isOpen}
        aria-label="Connection status details"
        className={`h-8 inline-flex items-center gap-1.5 px-2.5 rounded-[8px] border text-[12px] font-medium transition-colors duration-150 cursor-pointer ${statusMeta.pillClass}`}
      >
        <span className={`w-2 h-2 rounded-full ${statusMeta.dotClass}`} />
        <span className="hidden sm:inline">{statusMeta.label}</span>
        <ChevronDown className="w-3.5 h-3.5 opacity-70" />
      </button>

      {isOpen && (
        <div className="absolute right-0 mt-2 w-72 bg-white border border-[#E4E7EC] rounded-[10px] shadow-xl p-4 z-50 text-[#101828]">
          <div className="flex items-center justify-between pb-2.5 border-b border-[#E4E7EC]">
            <div className="flex items-center gap-2">
              <Wifi className="w-4 h-4 text-[#175CD3]" />
              <span className="text-[13px] font-semibold">Connection status</span>
            </div>
            <span className="text-[11px] font-medium text-[#475467]">{statusMeta.label}</span>
          </div>

          <dl className="mt-3 space-y-2 text-[12px]">
            <div className="flex items-center justify-between gap-2">
              <dt className="text-[#667085]">Backend server</dt>
              <dd className="font-medium text-[#101828]">{backendStatusLabel}</dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-[#667085]">Event stream</dt>
              <dd className="font-medium text-[#101828]">{wsConnectionState}</dd>
            </div>
            <div className="flex items-center justify-between gap-2">
              <dt className="text-[#667085]">Incidents loaded</dt>
              <dd className="font-medium text-[#101828] sa-tabular">{incidents.length}</dd>
            </div>
            {health?.api_latency_ms != null && (
              <div className="flex items-center justify-between gap-2">
                <dt className="text-[#667085]">API latency</dt>
                <dd className="font-medium text-[#101828] sa-tabular">{health.api_latency_ms} ms</dd>
              </div>
            )}
          </dl>

          <div className="mt-3 pt-3 border-t border-[#E4E7EC] flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={() => {
                void reconnectAndRefresh();
                setIsOpen(false);
              }}
              className="h-8 px-3 inline-flex items-center gap-1.5 rounded-[6px] bg-[#175CD3] hover:bg-[#1849A9] text-white text-[12px] font-medium transition-colors cursor-pointer"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              Reconnect
            </button>
            {APP_CONFIG.demoMode && (
              <button
                type="button"
                onClick={() => toggleMockMode(!isMockMode)}
                className="h-8 px-3 rounded-[6px] border border-[#E4E7EC] bg-white hover:bg-[#F7F9FC] text-[12px] font-medium text-[#344054] cursor-pointer"
              >
                {isMockMode ? 'Use live stream' : 'Use demo stream'}
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
