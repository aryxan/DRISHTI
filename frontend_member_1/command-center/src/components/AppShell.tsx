import type { EvidencePreview } from './EvidenceModal';
import React, { Suspense, lazy, useEffect, useRef, useState } from 'react';
import { CameraGrid } from './CameraGrid';
import { IncidentTable } from './IncidentTable';
import { AlertToast } from './AlertToast';
import { ConnectionIndicator } from './ConnectionIndicator';
import { DrishtiLoadingOverlay } from './DrishtiLoadingOverlay';
import { PortalFooter, PortalHeader, type PortalNavItem } from './PortalLayout';
import { SkeletonKpiCard } from './ui/CommandPrimitives';
import { useCommandCenter } from '../context/CommandCenterContext';
import { useAuth } from '../context/AuthContext';
import { matchesCameraQuery } from '../types/camera';
import {
  Activity,
  AlertTriangle,
  Cpu,
  FileText,
  Gauge,
  MapPin,
  MessageSquarePlus,
  Radio,
  RefreshCw,
  Search,
  Server,
  ShieldAlert,
  SlidersHorizontal,
  Video,
  X,
} from 'lucide-react';

const MapPanel = lazy(() => import('./MapPanel').then((m) => ({ default: m.MapPanel })));
const IncidentPanel = lazy(() =>
  import('./IncidentPanel').then((m) => ({ default: m.IncidentPanel }))
);
const EventTimeline = lazy(() =>
  import('./EventTimeline').then((m) => ({ default: m.EventTimeline }))
);
const ReportsView = lazy(() =>
  import('./ReportsView').then((m) => ({ default: m.ReportsView }))
);
const AdminComplaintPanel = lazy(() =>
  import('./AdminComplaintModal').then((m) => ({ default: m.AdminComplaintPanel }))
);
const SystemHealth = lazy(() =>
  import('./SystemHealth').then((m) => ({ default: m.SystemHealth }))
);
const EvidenceModal = lazy(() =>
  import('./EvidenceModal').then((m) => ({ default: m.EvidenceModal }))
);
const LoginModal = lazy(() =>
  import('./LoginModal').then((m) => ({ default: m.LoginModal }))
);
const ProfilePage = lazy(() =>
  import('./ProfilePage').then((m) => ({ default: m.ProfilePage }))
);

export type DashboardView =
  | 'all'
  | 'cameras'
  | 'map'
  | 'incidents'
  | 'status'
  | 'management'
  | 'reports'
  | 'complaints';

const SectionFallback: React.FC = () => (
  <div className="w-full space-y-4">
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
      <SkeletonKpiCard />
      <SkeletonKpiCard />
      <SkeletonKpiCard />
      <SkeletonKpiCard />
    </div>
  </div>
);

export const AppShell: React.FC = () => {
  const { user } = useAuth();
  const {
    cameras,
    incidents,
    health,
    isLoading,
    wsState,
    wsLatencyMs,
    lastSyncedAt,
    isStale,
    setLiveFeedsActive,
    setSelectedCamera,
    reconnectWebSocket,
    refreshData,
  } = useCommandCenter();

  const [activeView, setActiveView] = useState<DashboardView>('cameras');
  const [cameraSearch, setCameraSearch] = useState('');
  const [isSearchOpen, setIsSearchOpen] = useState(false);
  const [isHealthModalOpen, setIsHealthModalOpen] = useState(false);
  const [isLoginModalOpen, setIsLoginModalOpen] = useState(false);
  const [isProfileOpen, setIsProfileOpen] = useState(false);
  const [evidencePreview, setEvidencePreview] = useState<EvidencePreview | null>(
    null
  );
  const searchBoxRef = useRef<HTMLDivElement>(null);

  const isAdmin = user?.role === 'ADMIN';

  // Pause high-frequency camera frame polling when viewing non-video tabs
  useEffect(() => {
    setLiveFeedsActive(
      activeView === 'cameras' || activeView === 'all' || activeView === 'management'
    );
  }, [activeView, setLiveFeedsActive]);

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

  const backendHealthy = health?.status === 'healthy';
  const onlineCamerasCount = cameras.filter((c) => c.stream_status === 'online').length;
  const openIncidentsCount = incidents.filter((i) => i.status === 'open').length;

  const navItems: PortalNavItem[] = [
    { id: 'cameras', label: 'Live cameras', icon: Video },
    { id: 'map', label: 'Map', icon: MapPin },
    {
      id: 'incidents',
      label: 'Incidents',
      icon: ShieldAlert,
      badge: openIncidentsCount > 0 ? openIncidentsCount : undefined,
    },
    { id: 'status', label: 'System health', icon: Activity },
    { id: 'management', label: 'Camera management', icon: SlidersHorizontal },
    { id: 'reports', label: 'Reports', icon: FileText },
    { id: 'complaints', label: 'Complaint to Admin', icon: MessageSquarePlus },
  ];

  const latencyLabel =
    wsLatencyMs != null
      ? `${wsLatencyMs} ms`
      : health?.api_latency_ms != null
      ? `${health.api_latency_ms} ms`
      : 'Awaiting data';
  const fpsLabel = health?.fps_global != null ? `${health.fps_global} FPS` : 'Not reported';
  const gpuLabel =
    health?.gpu_utilization_pct != null ? `${health.gpu_utilization_pct}%` : 'Not reported';

  const searchControl = (
    <div ref={searchBoxRef} className="relative hidden md:block w-52 lg:w-64">
      <Search className="w-4 h-4 text-[#465E73] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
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
        placeholder="Search cameras"
        aria-label="Search cameras"
        className="w-full h-9 bg-white border border-[#D9E2EC] focus:border-[#175999] rounded-[6px] pl-9 pr-8 text-[13px] text-[#172C41] placeholder:text-[#6B7F93] focus:outline-none focus:ring-2 focus:ring-[#175999]/15 transition-colors"
      />
      {cameraSearch && (
        <button
          type="button"
          onClick={() => {
            setCameraSearch('');
            setIsSearchOpen(false);
          }}
          aria-label="Clear camera search"
          className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[#465E73] hover:text-[#172C41] cursor-pointer"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      )}

      {isSearchOpen && cameraSearch.trim() && (
        <div className="absolute left-0 right-0 mt-1.5 bg-white border border-[#D9E2EC] rounded-[8px] shadow-xl py-1.5 z-50 max-h-64 overflow-y-auto">
          {matchingCameras.length === 0 ? (
            <div className="px-3 py-2 text-[12px] text-[#465E73]">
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
                className="w-full text-left px-3 py-2 hover:bg-[#F1F6FC] flex items-center justify-between gap-2 transition-colors cursor-pointer"
              >
                <div className="min-w-0">
                  <div className="text-[13px] font-medium text-[#172C41] truncate">
                    {cam.camera_name}
                  </div>
                  <div className="text-[11px] text-[#465E73] truncate">
                    {cam.camera_id} · {cam.location_name}
                  </div>
                </div>
                <span
                  className={`w-2 h-2 rounded-full shrink-0 ${
                    cam.stream_status === 'online'
                      ? 'bg-[#087443]'
                      : cam.stream_status === 'degraded'
                      ? 'bg-[#925000]'
                      : 'bg-[#B42318]'
                  }`}
                />
              </button>
            ))
          )}
        </div>
      )}
    </div>
  );

  return (
    <div className="cc-shell min-h-screen flex flex-col bg-[#F3F6FA] text-[#172C41] selection:bg-[#175999]/15 selection:text-[#175999]">
      <PortalHeader
        moduleName="Command Centre"
        navItems={navItems}
        activeNavId={activeView === 'all' ? 'cameras' : activeView}
        onSelectNav={(id) => setActiveView(id as DashboardView)}
        searchSlot={searchControl}
        connectionSlot={<ConnectionIndicator />}
        onOpenLogin={() => setIsLoginModalOpen(true)}
        onOpenProfile={() => setIsProfileOpen(true)}
      />

      {/* Main Content */}
      <main
        id="main-content"
        className="flex-1 w-full max-w-[1600px] mx-auto px-4 sm:px-6 lg:px-8 py-5 sm:py-6 flex flex-col gap-5"
      >
        {isStale && (
          <div
            role="status"
            className="px-4 py-3 rounded-[6px] bg-[#FFF8E9] border border-[#EBC47D] border-l-4 border-l-[#D97706] flex flex-wrap items-center justify-between gap-3 text-[14px] text-[#784009]"
          >
            <div className="flex items-center gap-2.5">
              <AlertTriangle className="w-4 h-4 text-[#D97706] shrink-0" />
              <span>
                <strong className="font-semibold">Live updates interrupted.</strong> Displayed
                information may be out of date.
              </span>
            </div>
            <button
              type="button"
              onClick={() => {
                reconnectWebSocket();
                void refreshData();
              }}
              className="h-8 px-3.5 inline-flex items-center gap-1.5 rounded-[6px] bg-white border border-[#BFCDDC] text-[13px] font-medium text-[#10365B] hover:bg-[#F3F6FA] transition-colors cursor-pointer"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              Reconnect
            </button>
          </div>
        )}

        {/* 1. Live Cameras Overview */}
        {(activeView === 'cameras' || activeView === 'all') && (
          <div className="flex flex-col gap-5 w-full">
            <CameraGrid
              is2x2Mode={true}
              onOpenMap={() => setActiveView('map')}
              searchQuery={cameraSearch}
              onClearSearch={() => setCameraSearch('')}
            />
            <IncidentTable
              onSelectIncident={() => setActiveView('incidents')}
              onOpenAuth={() => setIsLoginModalOpen(true)}
            />
          </div>
        )}

        {/* 2. Operational Map */}
        {activeView === 'map' && (
          <div className="h-[calc(100vh-148px)] min-h-[580px] w-full">
            <Suspense fallback={<SectionFallback />}>
              <MapPanel isCompactMap={false} />
            </Suspense>
          </div>
        )}

        {/* 3. Active Incidents */}
        {activeView === 'incidents' && (
          <Suspense fallback={<SectionFallback />}>
            <IncidentPanel
              onViewEvidence={setEvidencePreview}
              onOpenAuth={() => setIsLoginModalOpen(true)}
            />
          </Suspense>
        )}

        {/* 4. System Health */}
        {activeView === 'status' && (
          <div className="w-full flex flex-col gap-5">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h1 className="text-[24px] sm:text-[26px] font-semibold text-[#101828]">
                  System health
                </h1>
                <p className="text-[14px] text-[#475467] mt-0.5">
                  Monitor backend availability, event stream connectivity, and camera performance.
                </p>
              </div>
              <div className="flex items-center gap-2.5">
                <button
                  type="button"
                  onClick={() => refreshData()}
                  disabled={isLoading}
                  className="h-9 px-3.5 inline-flex items-center gap-1.5 rounded-[8px] border border-[#E4E7EC] bg-white hover:bg-[#F7F9FC] text-[13px] font-medium text-[#344054] cursor-pointer disabled:opacity-50"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} />
                  Refresh
                </button>
                {isAdmin && (
                  <button
                    type="button"
                    onClick={() => setIsHealthModalOpen(true)}
                    className="h-9 px-3.5 inline-flex items-center gap-1.5 rounded-[8px] bg-[#175CD3] hover:bg-[#1849A9] text-white text-[13px] font-medium cursor-pointer"
                  >
                    Connection diagnostics
                  </button>
                )}
              </div>
            </div>

            {/* Top Metric Cards */}
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
              <div className="p-5 bg-white border border-[#E4E7EC] rounded-[12px]">
                <div className="flex items-center justify-between text-[13px] font-medium text-[#475467]">
                  <span>Backend availability</span>
                  <Server className="w-4 h-4 text-[#667085]" />
                </div>
                <div
                  className={`text-[24px] font-semibold mt-2 ${
                    backendHealthy ? 'text-[#067647]' : 'text-[#B54708]'
                  }`}
                >
                  {health
                    ? health.status === 'healthy'
                      ? 'Healthy'
                      : health.status === 'disconnected'
                      ? 'Unavailable'
                      : 'Degraded'
                    : 'Checking…'}
                </div>
                <div className="text-[12px] text-[#667085] mt-1 sa-tabular">
                  {health?.checked_at
                    ? `Checked ${new Date(health.checked_at).toLocaleTimeString()}`
                    : 'Awaiting measurement'}
                </div>
              </div>

              <div className="p-5 bg-white border border-[#E4E7EC] rounded-[12px]">
                <div className="flex items-center justify-between text-[13px] font-medium text-[#475467]">
                  <span>Event stream</span>
                  <Radio className="w-4 h-4 text-[#667085]" />
                </div>
                <div
                  className={`text-[24px] font-semibold mt-2 ${
                    wsState === 'OPEN' ? 'text-[#067647]' : 'text-[#B54708]'
                  }`}
                >
                  {wsState === 'OPEN'
                    ? 'Connected'
                    : wsState === 'CONNECTING'
                    ? 'Reconnecting'
                    : 'Disconnected'}
                </div>
                <div className="text-[12px] text-[#667085] mt-1 sa-tabular">
                  Response latency: {latencyLabel}
                </div>
              </div>

              <div className="p-5 bg-white border border-[#E4E7EC] rounded-[12px]">
                <div className="flex items-center justify-between text-[13px] font-medium text-[#475467]">
                  <span>Connected cameras</span>
                  <Video className="w-4 h-4 text-[#667085]" />
                </div>
                <div className="text-[24px] font-semibold text-[#101828] mt-2 sa-tabular">
                  {onlineCamerasCount} / {cameras.length}
                </div>
                <div className="text-[12px] text-[#667085] mt-1 sa-tabular">
                  Frame rate: {fpsLabel}
                </div>
              </div>

              <div className="p-5 bg-white border border-[#E4E7EC] rounded-[12px]">
                <div className="flex items-center justify-between text-[13px] font-medium text-[#475467]">
                  <span>Resource utilisation</span>
                  <Cpu className="w-4 h-4 text-[#667085]" />
                </div>
                <div className="text-[24px] font-semibold text-[#175CD3] mt-2 sa-tabular">
                  {gpuLabel}
                </div>
                <div className="text-[12px] text-[#667085] mt-1 sa-tabular">
                  Pending incidents: {openIncidentsCount}
                </div>
              </div>
            </div>

            {/* Middle Service & Performance Panels */}
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
              <div className="p-5 bg-white border border-[#E4E7EC] rounded-[12px] space-y-3">
                <div className="flex items-center gap-2 text-[14px] font-semibold text-[#101828]">
                  <Server className="w-4 h-4 text-[#175CD3]" />
                  Service health
                </div>
                <dl className="space-y-2 text-[13px]">
                  <div className="flex justify-between">
                    <dt className="text-[#667085]">API status</dt>
                    <dd className="font-medium text-[#101828]">
                      {backendHealthy ? 'Operational' : 'Check required'}
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-[#667085]">API latency</dt>
                    <dd className="font-medium text-[#101828] sa-tabular">
                      {health?.api_latency_ms != null ? `${health.api_latency_ms} ms` : 'Unavailable'}
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-[#667085]">Last synchronisation</dt>
                    <dd className="font-medium text-[#101828] sa-tabular">
                      {lastSyncedAt ? new Date(lastSyncedAt).toLocaleTimeString() : 'Awaiting data'}
                    </dd>
                  </div>
                </dl>
              </div>

              <div className="p-5 bg-white border border-[#E4E7EC] rounded-[12px] space-y-3">
                <div className="flex items-center gap-2 text-[14px] font-semibold text-[#101828]">
                  <Gauge className="w-4 h-4 text-[#175CD3]" />
                  Stream performance
                </div>
                <dl className="space-y-2 text-[13px]">
                  <div className="flex justify-between">
                    <dt className="text-[#667085]">Average frame rate</dt>
                    <dd className="font-medium text-[#101828] sa-tabular">{fpsLabel}</dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-[#667085]">Online streams</dt>
                    <dd className="font-medium text-[#101828] sa-tabular">
                      {onlineCamerasCount} of {cameras.length}
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-[#667085]">Quarantined nodes</dt>
                    <dd className="font-medium text-[#101828] sa-tabular">
                      {cameras.filter((c) => c.stream_status === 'quarantined').length}
                    </dd>
                  </div>
                </dl>
              </div>

              <div className="p-5 bg-white border border-[#E4E7EC] rounded-[12px] space-y-3">
                <div className="flex items-center gap-2 text-[14px] font-semibold text-[#101828]">
                  <Activity className="w-4 h-4 text-[#175CD3]" />
                  Synchronisation summary
                </div>
                <dl className="space-y-2 text-[13px]">
                  <div className="flex justify-between">
                    <dt className="text-[#667085]">Event stream</dt>
                    <dd className="font-medium text-[#101828]">
                      {wsState === 'OPEN' ? 'Connected' : 'Connection interrupted'}
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-[#667085]">Stream latency</dt>
                    <dd className="font-medium text-[#101828] sa-tabular">
                      {wsLatencyMs != null ? `${wsLatencyMs} ms` : 'Not reported'}
                    </dd>
                  </div>
                  <div className="flex justify-between">
                    <dt className="text-[#667085]">Open incidents</dt>
                    <dd className="font-medium text-[#101828] sa-tabular">{openIncidentsCount}</dd>
                  </div>
                </dl>
              </div>
            </div>

            {/* Bottom Activity Table */}
            <Suspense fallback={<SectionFallback />}>
              <EventTimeline />
            </Suspense>
          </div>
        )}

        {/* 5. Camera Management */}
        {activeView === 'management' && (
          <CameraGrid
            is2x2Mode={false}
            searchQuery={cameraSearch}
            onClearSearch={() => setCameraSearch('')}
          />
        )}

        {/* 6. Incident Reports */}
        {activeView === 'reports' && (
          <Suspense fallback={<SectionFallback />}>
            <ReportsView onOpenAuth={() => setIsLoginModalOpen(true)} />
          </Suspense>
        )}

        {/* 7. Complaint to Admin */}
        {activeView === 'complaints' && (
          <Suspense fallback={<SectionFallback />}>
            <AdminComplaintPanel
              sourcePortal="command-center"
              onOpenAuth={() => setIsLoginModalOpen(true)}
            />
          </Suspense>
        )}
      </main>

      <PortalFooter
        navLinks={[
          { label: 'Live Cameras', onClick: () => setActiveView('cameras') },
          { label: 'Map View', onClick: () => setActiveView('map') },
          { label: 'Active Incidents', onClick: () => setActiveView('incidents') },
          { label: 'System Health', onClick: () => setActiveView('status') },
          { label: 'Camera Management', onClick: () => setActiveView('management') },
          { label: 'Reports', onClick: () => setActiveView('reports') },
          { label: 'Complaint to Admin', onClick: () => setActiveView('complaints') },
          { label: 'Operator Login', onClick: () => setIsLoginModalOpen(true) },
        ]}
      />

      {/* Floating Alert Toasts */}
      <AlertToast />

      {/* Lazy Modals */}
      <Suspense fallback={null}>
        {isHealthModalOpen && (
          <SystemHealth
            isOpen={isHealthModalOpen}
            onClose={() => setIsHealthModalOpen(false)}
          />
        )}
        {evidencePreview && (
          <EvidenceModal
            media={evidencePreview}
            onClose={() => setEvidencePreview(null)}
          />
        )}
        {isLoginModalOpen && (
          <LoginModal
            isOpen={isLoginModalOpen}
            onClose={() => setIsLoginModalOpen(false)}
          />
        )}
        {isProfileOpen && (
          <ProfilePage
            isOpen={isProfileOpen}
            onClose={() => setIsProfileOpen(false)}
          />
        )}
      </Suspense>

      {/* Branded Initial Loading Overlay (never blocks once data is loaded) */}
      <DrishtiLoadingOverlay
        visible={isLoading && cameras.length === 0 && incidents.length === 0}
        portal="command-center"
        label="Loading cameras and incidents…"
      />
    </div>
  );
};
