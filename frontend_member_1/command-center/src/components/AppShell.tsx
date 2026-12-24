import React, { useState, useRef, useEffect } from 'react';
import { CameraGrid } from './CameraGrid';
import { MapPanel } from './MapPanel';
import { IncidentTable } from './IncidentTable';
import { IncidentPanel } from './IncidentPanel';
import { EventTimeline } from './EventTimeline';
import { AlertToast } from './AlertToast';
import { SystemHealth } from './SystemHealth';
import { EvidenceModal } from './EvidenceModal';
import { LoginModal } from './LoginModal';
import { UserMenu } from './UserMenu';
import { CurrentTime } from './CurrentTime';
import { ConnectionIndicator } from './ConnectionIndicator';
import { ConfigBanner } from './ConfigBanner';
import { ReportsView } from './ReportsView';
import GlassSurface from './reactbits/GlassSurface';
import { useCommandCenter } from '../context/CommandCenterContext';
import { matchesCameraQuery } from '../types/camera';
import {
  Activity,
  FileText,
  MapPin,
  Menu,
  Search,
  ShieldAlert,
  SlidersHorizontal,
  Video,
  X,
} from 'lucide-react';

export type DashboardView =
  | 'all'
  | 'cameras'
  | 'map'
  | 'incidents'
  | 'status'
  | 'management'
  | 'reports';

export const AppShell: React.FC = () => {
  const { cameras, incidents, health, wsState, setSelectedCamera } = useCommandCenter();
  const [activeView, setActiveView] = useState<DashboardView>('cameras');
  const [isSidebarOpen, setIsSidebarOpen] = useState(true);
  const [cameraSearch, setCameraSearch] = useState('');
  const [isSearchOpen, setIsSearchOpen] = useState(false);
  const [isHealthModalOpen, setIsHealthModalOpen] = useState(false);
  const [isLoginModalOpen, setIsLoginModalOpen] = useState(false);
  const [evidencePreview, setEvidencePreview] = useState<{ uri: string; title: string } | null>(
    null
  );
  const searchBoxRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (searchBoxRef.current && !searchBoxRef.current.contains(event.target as Node)) {
        setIsSearchOpen(false);
      }
    };
    if (isSearchOpen) {
      document.addEventListener('mousedown', handleClickOutside);
    }
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, [isSearchOpen]);

  const matchingCameras = cameraSearch.trim()
    ? cameras.filter((cam) => matchesCameraQuery(cam, cameraSearch))
    : [];

  const navItems = [
    { id: 'cameras', label: 'Live Cameras', icon: Video },
    { id: 'map', label: 'Map View', icon: MapPin },
    { id: 'incidents', label: 'Active Incidents', icon: ShieldAlert },
    { id: 'status', label: 'System Status', icon: Activity },
    { id: 'management', label: 'Camera Management', icon: SlidersHorizontal },
    { id: 'reports', label: 'Reports', icon: FileText },
  ] as const;

  const backendHealthy = health?.status === 'healthy';
  const latencyLabel = health?.api_latency_ms != null ? `${health.api_latency_ms} ms` : 'N/A';
  const fpsLabel = health?.fps_global != null ? `${health.fps_global}` : 'N/A';
  const gpuLabel =
    health?.gpu_utilization_pct != null ? `${health.gpu_utilization_pct}%` : 'N/A';

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A] flex flex-row font-sans selection:bg-[#1D4ED8]/15 selection:text-[#1D4ED8]">
      {/* 1. Left Navigation Sidebar */}
      <aside
        className={`bg-white border-r border-slate-200 flex flex-col justify-between shrink-0 select-none min-h-screen text-[#0F172A] transition-all duration-300 ease-in-out ${
          isSidebarOpen ? 'w-60 xl:w-64 p-4' : 'w-0 p-0 overflow-hidden border-r-0'
        }`}
      >
        <div className="flex flex-col gap-5 min-w-[208px]">
          <button
            onClick={() => setIsSidebarOpen(false)}
            title="Click DRISHTI icon to hide sidebar"
            className="flex items-center gap-2.5 px-1 py-1 text-left rounded-xl hover:bg-slate-100 transition-all cursor-pointer group"
          >
            <img
              src="/logo.svg"
              alt="DRISHTI Logo"
              className="w-8 h-8 rounded-lg shadow-xs group-hover:scale-105 transition-transform shrink-0"
            />
            <div className="flex-1 min-w-0">
              <h1 className="text-sm font-bold tracking-wider text-[#0F172A] font-heading uppercase flex items-center justify-between">
                <span>DRISHTI</span>
                <Menu className="w-4 h-4 text-slate-500 group-hover:text-[#1D4ED8] transition-colors" />
              </h1>
              <p className="text-[11px] text-slate-500 font-sans font-medium">Command Center</p>
            </div>
          </button>

          <nav className="flex flex-col gap-1.5">
            {navItems.map((item) => {
              const Icon = item.icon;
              const isActive =
                activeView === item.id || (item.id === 'cameras' && activeView === 'all');
              return (
                <button
                  key={item.id}
                  onClick={() => setActiveView(item.id)}
                  className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-xs font-medium transition-all duration-200 cursor-pointer ${
                    isActive
                      ? 'bg-[#1D4ED8] text-white font-bold shadow-[0_4px_14px_rgba(29,78,216,0.28)] border border-[#1D4ED8] -translate-y-0.5'
                      : 'text-slate-600 hover:text-[#0F172A] hover:bg-slate-100'
                  }`}
                >
                  <Icon className="w-4 h-4 shrink-0" />
                  <span className="truncate">{item.label}</span>
                </button>
              );
            })}
          </nav>
        </div>

        {/* Sidebar Footer: Live Backend Status */}
        <div className="pt-3 border-t border-slate-200 flex flex-col gap-2">
          <button
            type="button"
            onClick={() => setIsHealthModalOpen(true)}
            className="flex items-center justify-between text-[10px] font-mono text-slate-600 hover:text-[#1D4ED8] px-1 cursor-pointer"
          >
            <span className="flex items-center gap-1.5">
              <span
                className={`w-1.5 h-1.5 rounded-full ${
                  backendHealthy ? 'bg-emerald-500 animate-pulse' : 'bg-amber-500'
                }`}
              />
              {backendHealthy ? 'BACKEND ONLINE' : 'BACKEND CHECK'}
            </span>
            <span>{latencyLabel}</span>
          </button>
        </div>
      </aside>

      {/* 2. Main Stage */}
      <div className="flex-1 flex flex-col min-w-0 overflow-y-auto">
        <header className="px-5 py-3.5 bg-white/95 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3 sticky top-0 z-20 backdrop-blur-md shadow-[0_4px_20px_rgba(15,23,42,0.04)]">
          <div className="flex items-center gap-3">
            {!isSidebarOpen && (
              <button
                onClick={() => setIsSidebarOpen(true)}
                title="Click DRISHTI icon to show sidebar"
                className="flex items-center gap-2 px-2.5 py-1.5 -ml-1 rounded-xl bg-white hover:bg-slate-50 border border-slate-200 text-[#0F172A] shadow-sm hover:shadow-md transition-all cursor-pointer group"
              >
                <img
                  src="/logo.svg"
                  alt="DRISHTI Logo"
                  className="w-6 h-6 rounded-md group-hover:scale-105 transition-transform"
                />
                <span className="text-xs font-bold font-sans tracking-wider text-[#0F172A] uppercase">
                  DRISHTI
                </span>
              </button>
            )}
            <div
              className={`w-2.5 h-2.5 rounded-full ${
                backendHealthy ? 'bg-[#1D4ED8] animate-pulse' : 'bg-amber-500'
              }`}
            />
            <div>
              <h2 className="text-xl md:text-2xl font-heading font-bold tracking-tight text-[#0F172A] leading-tight uppercase">
                COMMAND CENTER
              </h2>
              <div className="text-[11px] text-slate-500 font-medium">
                Live Monitoring &amp; Operational Dashboard
              </div>
            </div>
          </div>

          <div className="flex items-center gap-3 flex-wrap">
            {/* Camera Search Bar */}
            <div ref={searchBoxRef} className="relative w-56 sm:w-64 lg:w-72">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="text"
                value={cameraSearch}
                onChange={(e) => {
                  setCameraSearch(e.target.value);
                  setIsSearchOpen(true);
                }}
                onFocus={() => {
                  if (cameraSearch.trim()) setIsSearchOpen(true);
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Escape') {
                    setIsSearchOpen(false);
                  } else if (e.key === 'Enter' && matchingCameras.length > 0) {
                    setSelectedCamera(matchingCameras[0]);
                    if (activeView !== 'cameras' && activeView !== 'management') {
                      setActiveView('cameras');
                    }
                    setIsSearchOpen(false);
                  }
                }}
                placeholder="Search camera (ID, name, area)..."
                aria-label="Search cameras"
                className="w-full bg-[#F8FAFC] border border-slate-200 focus:border-[#1D4ED8] focus:bg-white rounded-xl pl-9 pr-8 py-1.5 text-xs text-[#0F172A] placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-[#1D4ED8]/15 transition-all"
              />
              {cameraSearch && (
                <button
                  type="button"
                  onClick={() => {
                    setCameraSearch('');
                    setIsSearchOpen(false);
                  }}
                  title="Clear search"
                  className="absolute right-2 top-1/2 -translate-y-1/2 p-0.5 rounded text-slate-400 hover:text-[#C2410C] cursor-pointer"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}

              {isSearchOpen && cameraSearch.trim() && (
                <div className="absolute left-0 right-0 mt-1.5 bg-white border border-slate-200 rounded-xl shadow-xl py-1.5 z-50 max-h-64 overflow-y-auto">
                  {matchingCameras.length === 0 ? (
                    <div className="px-3 py-2 text-xs text-slate-500 font-mono">
                      No matching cameras
                    </div>
                  ) : (
                    matchingCameras.map((cam) => (
                      <button
                        key={cam.camera_id}
                        type="button"
                        onClick={() => {
                          setSelectedCamera(cam);
                          setCameraSearch(cam.camera_id);
                          setIsSearchOpen(false);
                          if (activeView !== 'cameras' && activeView !== 'management') {
                            setActiveView('cameras');
                          }
                        }}
                        className="w-full text-left px-3 py-2 hover:bg-[#F8FAFC] flex items-center justify-between gap-2 transition-colors cursor-pointer"
                      >
                        <div className="min-w-0">
                          <div className="text-xs font-bold text-[#0F172A] truncate">
                            {cam.camera_name}
                          </div>
                          <div className="text-[10px] text-slate-500 truncate font-mono">
                            {cam.camera_id} • {cam.location_name}
                          </div>
                        </div>
                        <span
                          className={`w-2 h-2 rounded-full shrink-0 ${
                            cam.stream_status === 'online'
                              ? 'bg-emerald-500'
                              : cam.stream_status === 'degraded'
                              ? 'bg-amber-500'
                              : 'bg-red-500'
                          }`}
                        />
                      </button>
                    ))
                  )}
                </div>
              )}
            </div>

            <ConnectionIndicator />
            <CurrentTime />
            <UserMenu onOpenLogin={() => setIsLoginModalOpen(true)} />
          </div>
        </header>

        {/* Dynamic View Routing */}
        <main className="p-4 md:p-6 flex-1 flex flex-col gap-4">
          {/* GlassSurface Quick Navigation Strip */}
          <div className="w-full overflow-x-auto pb-1">
            <GlassSurface
              width="100%"
              height={52}
              borderRadius={18}
              tint="#ffffff"
              tintOpacity={0.74}
              frost={10}
              shine={0.85}
              shadow={0.22}
              elasticity={0.35}
              adaptive={false}
            >
              <nav
                aria-label="Quick view navigation"
                className="w-full px-2.5 flex items-center gap-1.5 overflow-x-auto no-scrollbar"
              >
                {navItems.map((item) => {
                  const Icon = item.icon;
                  const isActive =
                    activeView === item.id || (item.id === 'cameras' && activeView === 'all');
                  return (
                    <button
                      key={`glass-${item.id}`}
                      type="button"
                      onClick={() => setActiveView(item.id)}
                      className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-medium whitespace-nowrap transition-all cursor-pointer ${
                        isActive
                          ? 'bg-[#1D4ED8] text-white font-bold shadow-xs'
                          : 'text-slate-700 hover:text-[#0F172A] hover:bg-slate-900/5'
                      }`}
                    >
                      <Icon className="w-3.5 h-3.5 shrink-0" />
                      <span>{item.label}</span>
                    </button>
                  );
                })}
              </nav>
            </GlassSurface>
          </div>

          <ConfigBanner onOpenAuth={() => setIsLoginModalOpen(true)} />

          {/* Main Dashboard Layout (Live Cameras Overview) */}
          {(activeView === 'cameras' || activeView === 'all') && (
            <div className="flex flex-col gap-4 w-full">
              <div className="w-full flex">
                <CameraGrid
                  is2x2Mode={true}
                  onOpenMap={() => setActiveView('map')}
                  searchQuery={cameraSearch}
                  onClearSearch={() => setCameraSearch('')}
                />
              </div>

              <div className="w-full">
                <IncidentTable
                  onSelectIncident={() => {
                    setActiveView('incidents');
                  }}
                  onOpenAuth={() => setIsLoginModalOpen(true)}
                />
              </div>
            </div>
          )}

          {/* Full Map View */}
          {activeView === 'map' && (
            <div className="h-[calc(100vh-140px)] min-h-[600px] w-full">
              <MapPanel isCompactMap={false} />
            </div>
          )}

          {/* Full Incident Queue View */}
          {activeView === 'incidents' && (
            <div className="h-[calc(100vh-140px)] min-h-[600px] max-w-5xl mx-auto w-full">
              <IncidentPanel
                onViewEvidence={(uri, title) => setEvidencePreview({ uri, title })}
                onOpenAuth={() => setIsLoginModalOpen(true)}
              />
            </div>
          )}

          {/* System Status View */}
          {activeView === 'status' && (
            <div className="max-w-4xl mx-auto w-full flex flex-col gap-5 py-2">
              <div className="p-6 bg-white border border-slate-200 rounded-2xl shadow-[0_10px_30px_-5px_rgba(15,23,42,0.06)]">
                <div className="flex items-center justify-between mb-4">
                  <h3 className="text-sm font-bold font-heading text-[#0F172A] uppercase tracking-wider flex items-center gap-2">
                    <Activity className="w-4 h-4 text-[#1D4ED8]" />
                    Live Operational Telemetry
                  </h3>
                  <button
                    type="button"
                    onClick={() => setIsHealthModalOpen(true)}
                    className="text-xs font-mono text-[#1D4ED8] hover:underline cursor-pointer"
                  >
                    Open Endpoint Diagnostics
                  </button>
                </div>
                <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                  <div className="p-3 bg-[#F8FAFC] rounded-xl border border-slate-200">
                    <div className="text-[10px] font-mono text-slate-500">BACKEND STATUS</div>
                    <div
                      className={`text-lg font-black font-mono mt-1 ${
                        backendHealthy ? 'text-emerald-600' : 'text-amber-600'
                      }`}
                    >
                      {health ? health.status.toUpperCase() : 'CHECKING'}
                    </div>
                  </div>
                  <div className="p-3 bg-[#F8FAFC] rounded-xl border border-slate-200">
                    <div className="text-[10px] font-mono text-slate-500">LATENCY</div>
                    <div className="text-lg font-black text-[#0F172A] font-mono mt-1">
                      {latencyLabel}
                    </div>
                  </div>
                  <div className="p-3 bg-[#F8FAFC] rounded-xl border border-slate-200">
                    <div className="text-[10px] font-mono text-slate-500">GLOBAL FPS</div>
                    <div className="text-lg font-black text-[#0F172A] font-mono mt-1">
                      {fpsLabel}
                    </div>
                  </div>
                  <div className="p-3 bg-[#F8FAFC] rounded-xl border border-slate-200">
                    <div className="text-[10px] font-mono text-slate-500">GPU LOAD</div>
                    <div className="text-lg font-black text-[#1D4ED8] font-mono mt-1">
                      {gpuLabel}
                    </div>
                  </div>
                </div>
              </div>
              <EventTimeline />
            </div>
          )}

          {/* Camera Management View */}
          {activeView === 'management' && (
            <div className="h-[calc(100vh-140px)] min-h-[600px] w-full">
              <CameraGrid
                is2x2Mode={false}
                searchQuery={cameraSearch}
                onClearSearch={() => setCameraSearch('')}
              />
            </div>
          )}

          {/* Reports View */}
          {activeView === 'reports' && (
            <ReportsView onOpenAuth={() => setIsLoginModalOpen(true)} />
          )}
        </main>

        {/* Command Center Footer */}
        <footer className="mt-auto bg-white/95 border-t border-slate-200 px-5 py-3 flex flex-wrap items-center justify-between gap-3 text-xs text-slate-600 font-sans shadow-[0_-4px_20px_rgba(15,23,42,0.03)]">
          <div className="flex items-center gap-4 flex-wrap">
            <div className="flex items-center gap-2 font-mono text-[11px] font-semibold text-[#0F172A]">
              <span
                className={`w-2 h-2 rounded-full ${
                  backendHealthy ? 'bg-[#1D4ED8] animate-pulse' : 'bg-amber-500'
                }`}
              />
              <span>
                BACKEND: {health ? health.status.toUpperCase() : 'CHECKING'}
              </span>
            </div>
            <span className="text-slate-300 hidden sm:inline">|</span>
            <div className="text-[11px] font-mono text-slate-500">
              WS: <span className="font-semibold text-[#0F172A]">{wsState}</span>
            </div>
            <span className="text-slate-300 hidden md:inline">|</span>
            <div className="text-[11px] font-mono text-slate-500 hidden md:flex items-center gap-3">
              <span>
                LATENCY: <strong className="text-[#0F172A] font-mono">{latencyLabel}</strong>
              </span>
              <span>
                CAMERAS: <strong className="text-[#0F172A] font-mono">{cameras.length}</strong>
              </span>
              <span>
                INCIDENTS: <strong className="text-[#1D4ED8] font-mono">{incidents.length}</strong>
              </span>
            </div>
          </div>

          <div className="flex items-center gap-3 text-[11px] font-mono text-slate-500">
            <span className="text-[#0F172A] font-semibold">DRISHTI Command Center</span>
            <span className="text-slate-300">•</span>
            <span>Live Sync</span>
          </div>
        </footer>
      </div>

      {/* Floating Alert Toasts */}
      <AlertToast />

      {/* Modals */}
      <SystemHealth
        isOpen={isHealthModalOpen}
        onClose={() => setIsHealthModalOpen(false)}
      />
      <EvidenceModal
        evidenceUri={evidencePreview?.uri || null}
        title={evidencePreview?.title || null}
        onClose={() => setEvidencePreview(null)}
      />
      <LoginModal
        isOpen={isLoginModalOpen}
        onClose={() => setIsLoginModalOpen(false)}
      />
    </div>
  );
};
