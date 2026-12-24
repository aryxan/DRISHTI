import React, { useState, useEffect } from 'react';
import { APP_CONFIG } from '../config/env';
import { useCommandCenter } from '../context/CommandCenterContext';
import { apiService } from '../services/api';
import type { SystemHealthData } from '../types/websocket';
import { Activity, CheckCircle2, Cpu, Server, ShieldCheck, X, XCircle, Zap } from 'lucide-react';

interface SystemHealthProps {
  isOpen: boolean;
  onClose: () => void;
}

export const SystemHealth: React.FC<SystemHealthProps> = ({ isOpen, onClose }) => {
  const { cameras, incidents, wsState, incidentsError } = useCommandCenter();
  const [health, setHealth] = useState<SystemHealthData | null>(null);

  useEffect(() => {
    if (isOpen) {
      const activeCams = cameras.filter((c) => c.stream_status === 'online').length;
      const openIncs = incidents.filter((i) => i.status === 'open').length;
      apiService.fetchHealth(activeCams, cameras.length, openIncs).then((data) => {
        setHealth(data);
      });
    }
  }, [isOpen, cameras, incidents]);

  if (!isOpen) return null;

  const isHealthy = health?.status === 'healthy';

  const endpoints = [
    {
      name: `Backend Health (${APP_CONFIG.apiBaseUrl}/health)`,
      ok: isHealthy,
      status: health ? health.status.toUpperCase() : 'CHECKING',
      latency: health?.api_latency_ms != null ? `${health.api_latency_ms}ms` : 'N/A',
    },
    {
      name: `WebSocket Alerts (${APP_CONFIG.wsBaseUrl})`,
      ok: wsState === 'OPEN',
      status: wsState,
      latency: wsState === 'OPEN' ? 'LIVE' : 'N/A',
    },
    {
      name: `Incidents API (/api/v1/incidents)`,
      ok: !incidentsError,
      status: incidentsError ? 'ERROR / AUTH' : `${incidents.length} LOADED`,
      latency: health?.api_latency_ms != null ? `${health.api_latency_ms}ms` : 'N/A',
    },
    {
      name: `Edge Camera Node (${APP_CONFIG.edgeNodeUrl})`,
      ok: true,
      status: 'CONFIGURED',
      latency: 'EXTERNAL',
    },
  ];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/40 backdrop-blur-xs animate-in fade-in">
      <div className="bg-white border border-slate-200 rounded-2xl max-w-xl w-full p-6 shadow-2xl relative text-slate-900">
        <div className="flex items-center justify-between pb-4 border-b border-slate-100">
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-700">
              <ShieldCheck className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-base font-bold text-slate-900 font-mono">
                System Telemetry &amp; Health Diagnostics
              </h3>
              <p className="text-xs text-slate-500">
                Live DRISHTI Backend &amp; Stream Connectivity
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition-colors cursor-pointer"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Telemetry Metrics Grid */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 my-5">
          <div className="p-3 bg-slate-50 border border-slate-200 rounded-xl shadow-2xs">
            <div className="text-[10px] text-slate-500 font-mono flex items-center gap-1 font-medium">
              <Activity className="w-3 h-3 text-slate-600" />
              API LATENCY
            </div>
            <div className="text-lg font-mono font-bold text-slate-900 mt-1">
              {health?.api_latency_ms != null ? `${health.api_latency_ms} ms` : 'N/A'}
            </div>
          </div>

          <div className="p-3 bg-slate-50 border border-slate-200 rounded-xl shadow-2xs">
            <div className="text-[10px] text-slate-500 font-mono flex items-center gap-1 font-medium">
              <Zap className="w-3 h-3 text-emerald-600" />
              GLOBAL FPS
            </div>
            <div className="text-lg font-mono font-bold text-emerald-700 mt-1">
              {health?.fps_global != null ? health.fps_global : 'N/A'}
            </div>
          </div>

          <div className="p-3 bg-slate-50 border border-slate-200 rounded-xl shadow-2xs">
            <div className="text-[10px] text-slate-500 font-mono flex items-center gap-1 font-medium">
              <Cpu className="w-3 h-3 text-amber-600" />
              GPU UTIL
            </div>
            <div className="text-lg font-mono font-bold text-amber-700 mt-1">
              {health?.gpu_utilization_pct != null ? `${health.gpu_utilization_pct}%` : 'N/A'}
            </div>
          </div>

          <div className="p-3 bg-slate-50 border border-slate-200 rounded-xl shadow-2xs">
            <div className="text-[10px] text-slate-500 font-mono flex items-center gap-1 font-medium">
              <Server className="w-3 h-3 text-slate-600" />
              STREAMS
            </div>
            <div className="text-lg font-mono font-bold text-slate-900 mt-1">
              {cameras.filter((c) => c.stream_status === 'online').length}/{cameras.length}
            </div>
          </div>
        </div>

        {/* Live Endpoints Checklist */}
        <div>
          <h4 className="text-xs font-mono font-bold text-slate-700 uppercase mb-3">
            Configured Endpoints &amp; Live Checks
          </h4>
          <div className="space-y-2">
            {endpoints.map((svc, idx) => (
              <div
                key={idx}
                className="p-2.5 bg-slate-50 border border-slate-200 rounded-lg flex items-center justify-between gap-2 text-xs"
              >
                <div className="flex items-center gap-2 min-w-0">
                  {svc.ok ? (
                    <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />
                  ) : (
                    <XCircle className="w-4 h-4 text-amber-600 shrink-0" />
                  )}
                  <span className="font-mono text-slate-800 font-medium truncate">{svc.name}</span>
                </div>
                <div className="flex items-center gap-3 font-mono text-[11px] shrink-0">
                  <span className="text-slate-500">{svc.latency}</span>
                  <span
                    className={`px-2 py-0.5 rounded border font-semibold ${
                      svc.ok
                        ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                        : 'bg-amber-50 text-amber-800 border-amber-200'
                    }`}
                  >
                    {svc.status}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="mt-6 flex justify-end">
          <button
            onClick={onClose}
            className="px-4 py-2 bg-slate-900 hover:bg-slate-800 text-white text-xs font-mono rounded-lg transition-colors cursor-pointer shadow-xs font-medium"
          >
            Close Diagnostics
          </button>
        </div>
      </div>
    </div>
  );
};
