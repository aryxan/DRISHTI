import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useCommandCenter } from '../context/CommandCenterContext';
import { CameraCard } from './CameraCard';
import { CameraMediaFeed } from './CameraMediaFeed';
import type { WhepConnectionState } from './WhepVideoPlayer';
import { matchesCameraQuery, type CameraCardData } from '../types/camera';
import {
  Camera,
  LayoutGrid,
  List,
  MapPin,
  Maximize2,
  Minimize2,
  RotateCcw,
  Search,
  ShieldAlert,
  ShieldOff,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';

interface CameraGridProps {
  is2x2Mode?: boolean;
  onOpenMap?: () => void;
  searchQuery?: string;
  onClearSearch?: () => void;
}

type GridLayoutOption = '1x1' | '2x1' | '2x2' | '3x3' | '4x4';

const LAYOUT_MAX_SLOTS: Record<GridLayoutOption, number> = {
  '1x1': 1,
  '2x1': 2,
  '2x2': 4,
  '3x3': 9,
  '4x4': 16,
};

const LAYOUT_GRID_CLASS: Record<GridLayoutOption, string> = {
  '1x1': 'grid-cols-1 max-w-4xl mx-auto',
  '2x1': 'grid-cols-1 md:grid-cols-2',
  '2x2': 'grid-cols-1 sm:grid-cols-2',
  '3x3': 'grid-cols-1 sm:grid-cols-2 lg:grid-cols-3',
  '4x4': 'grid-cols-1 sm:grid-cols-2 lg:grid-cols-4',
};

export const CameraGrid: React.FC<CameraGridProps> = ({
  is2x2Mode = false,
  onOpenMap,
  searchQuery = '',
  onClearSearch,
}) => {
  const {
    cameras,
    isLoading,
    selectedCamera,
    setSelectedCamera,
    quarantineCamera,
    releaseCameraQuarantine,
  } = useCommandCenter();

  const [filter, setFilter] = useState<'all' | 'online' | 'attention'>('all');
  const [layout, setLayout] = useState<GridLayoutOption | 'auto'>('auto');
  const [managementViewMode, setManagementViewMode] = useState<'grid' | 'list'>('grid');
  const [spotlightCameraId, setSpotlightCameraId] = useState<string | null>(null);
  const [expandedCameraId, setExpandedCameraId] = useState<string | null>(null);
  const [zoomLevel, setZoomLevel] = useState(1);
  const [confirmAction, setConfirmAction] = useState<{
    type: 'quarantine' | 'release';
    camera: CameraCardData;
  } | null>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [playbackStates, setPlaybackStates] = useState<Record<string, WhepConnectionState>>({});

  const handlePlaybackChange = useCallback((cameraId: string, nextState: WhepConnectionState) => {
    setPlaybackStates((prev) => (prev[cameraId] === nextState ? prev : { ...prev, [cameraId]: nextState }));
  }, []);

  const spotlightCamera = spotlightCameraId
    ? cameras.find((c) => c.camera_id === spotlightCameraId) ?? null
    : null;
  const expandedCamera = expandedCameraId
    ? cameras.find((c) => c.camera_id === expandedCameraId) ?? null
    : null;

  const effectiveLayout: GridLayoutOption = useMemo(() => {
    if (layout !== 'auto') return layout;
    if (cameras.length <= 1) return '1x1';
    if (cameras.length === 2) return '2x1';
    if (cameras.length <= 4) return '2x2';
    if (cameras.length <= 9) return '3x3';
    return '4x4';
  }, [layout, cameras.length]);

  const handleOpenExpandedCamera = (cam: CameraCardData) => {
    setSelectedCamera(cam);
    setZoomLevel(1);
    setExpandedCameraId(cam.camera_id);
  };

  const handleCloseExpandedCamera = () => {
    setExpandedCameraId(null);
    setZoomLevel(1);
  };

  const handleZoomIn = () => setZoomLevel((z) => Math.min(4, Number((z + 0.25).toFixed(2))));
  const handleZoomOut = () => setZoomLevel((z) => Math.max(1, Number((z - 0.25).toFixed(2))));
  const handleZoomReset = () => setZoomLevel(1);

  const handleOpenCameraOnMap = (cam: CameraCardData) => {
    setSelectedCamera(cam);
    handleCloseExpandedCamera();
    onOpenMap?.();
  };

  const handleConfirmSecurityAction = async () => {
    if (!confirmAction) return;
    setActionBusy(true);
    try {
      if (confirmAction.type === 'quarantine') {
        await quarantineCamera(
          confirmAction.camera.camera_id,
          'Manual quarantine from Camera Management'
        );
      } else {
        await releaseCameraQuarantine(confirmAction.camera.camera_id);
      }
      setConfirmAction(null);
    } finally {
      setActionBusy(false);
    }
  };

  useEffect(() => {
    if (!expandedCamera) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        handleCloseExpandedCamera();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [expandedCamera]);

  const onlineCount = cameras.filter((c) => c.stream_status === 'online').length;
  const streamingCount = cameras.filter((c) => playbackStates[c.camera_id] === 'playing').length;

  // 1. LIVE CAMERAS WORKSPACE
  if (is2x2Mode) {
    const hasSearch = searchQuery.trim().length > 0;
    const filtered = cameras.filter((cam) => {
      if (hasSearch && !matchesCameraQuery(cam, searchQuery)) return false;
      if (filter === 'online') return playbackStates[cam.camera_id] === 'playing';
      if (filter === 'attention') return playbackStates[cam.camera_id] !== 'playing' || cam.active_track_count > 0;
      return true;
    });
    const maxSlots = LAYOUT_MAX_SLOTS[effectiveLayout];
    const visibleCameras = filtered.slice(0, maxSlots);

    return (
      <div className="w-full flex flex-col gap-4">
        {/* Compact Toolbar */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-3">
            <div>
              <h1 className="text-[22px] sm:text-[24px] font-semibold text-[#101828]">
                Live cameras
              </h1>
              <p className="text-[13px] text-[#475467]">
                <span className="sa-tabular font-medium text-[#101828]">{cameras.length}</span>{' '}
                {cameras.length === 1 ? 'camera' : 'cameras'} registered ·{' '}
                <span
                  className={`sa-tabular font-medium ${
                    streamingCount > 0 ? 'text-[#067647]' : 'text-[#475467]'
                  }`}
                >
                  {streamingCount}
                </span>{' '}
                streaming
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Status Filter */}
            <div className="inline-flex items-center bg-white border border-[#E4E7EC] rounded-[8px] p-0.5 text-[12px]">
              {(
                [
                  { id: 'all', label: 'All' },
                  { id: 'online', label: 'Live' },
                  { id: 'attention', label: 'Attention' },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setFilter(tab.id)}
                  className={`px-2.5 py-1 rounded-[6px] font-medium transition-colors cursor-pointer ${
                    filter === tab.id
                      ? 'bg-[#175CD3] text-white'
                      : 'text-[#475467] hover:text-[#101828]'
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            {/* Grid Layout Selector */}
            <div className="inline-flex items-center bg-white border border-[#E4E7EC] rounded-[8px] p-0.5 text-[12px]">
              {(['1x1', '2x1', '2x2', '3x3', '4x4'] as GridLayoutOption[]).map((opt) => (
                <button
                  key={opt}
                  type="button"
                  onClick={() => setLayout(opt)}
                  className={`px-2 py-1 rounded-[6px] font-medium transition-colors cursor-pointer ${
                    effectiveLayout === opt
                      ? 'bg-[#EFF6FF] text-[#175CD3]'
                      : 'text-[#475467] hover:text-[#101828]'
                  }`}
                >
                  {opt === '2x1' ? 'Split' : opt}
                </button>
              ))}
            </div>

            {visibleCameras[0] && (
              <button
                type="button"
                onClick={() => handleOpenExpandedCamera(selectedCamera || visibleCameras[0])}
                className="h-8 px-3 inline-flex items-center gap-1.5 rounded-[8px] border border-[#E4E7EC] bg-white hover:bg-[#F7F9FC] text-[12px] font-medium text-[#344054] cursor-pointer"
              >
                <Maximize2 className="w-3.5 h-3.5" />
                <span>Fullscreen</span>
              </button>
            )}
          </div>
        </div>

        {/* Video Grid */}
        {visibleCameras.length === 0 ? (
          <div className="w-full py-14 px-4 bg-white border border-[#E4E7EC] rounded-[12px] flex flex-col items-center justify-center text-center gap-3">
            <div className="w-11 h-11 rounded-full bg-[#F7F9FC] border border-[#E4E7EC] flex items-center justify-center text-[#667085]">
              {hasSearch ? <Search className="w-5 h-5" /> : <Camera className="w-5 h-5" />}
            </div>
            <div>
              <p className="text-[14px] font-semibold text-[#101828]">
                {hasSearch
                  ? `No cameras match "${searchQuery}"`
                  : isLoading
                  ? 'Loading camera feeds…'
                  : 'No camera streams available'}
              </p>
              <p className="text-[13px] text-[#667085] mt-1">
                {hasSearch
                  ? 'Try searching by camera ID, name, or zone.'
                  : 'Registered cameras will appear here automatically once online.'}
              </p>
            </div>
            {hasSearch && onClearSearch && (
              <button
                type="button"
                onClick={onClearSearch}
                className="h-8 px-3 text-[12px] font-medium rounded-[6px] bg-[#175CD3] hover:bg-[#1849A9] text-white transition-colors cursor-pointer"
              >
                Clear search
              </button>
            )}
          </div>
        ) : (
          <div className={`grid gap-3.5 w-full ${LAYOUT_GRID_CLASS[effectiveLayout]}`}>
            {visibleCameras.map((cam) => {
              const isSelected = selectedCamera?.camera_id === cam.camera_id;
              return (
                <div
                  key={cam.camera_id}
                  onClick={() => handleOpenExpandedCamera(cam)}
                  title={`Expand ${cam.camera_name}`}
                  className={`relative aspect-video rounded-[10px] overflow-hidden bg-[#0B1220] border transition-colors duration-150 cursor-pointer group ${
                    isSelected
                      ? 'border-[#175CD3] ring-2 ring-[#175CD3]/30'
                      : 'border-[#E4E7EC] hover:border-[#175CD3]/60'
                  }`}
                >
                  <CameraMediaFeed
                    camera={cam}
                    popOutOffsetClass="top-2.5 right-11"
                    onPlaybackStateChange={(st) => handlePlaybackChange(cam.camera_id, st)}
                  />

                  {/* Expand icon on hover */}
                  <div className="absolute top-2.5 right-2.5 p-1.5 rounded-[6px] bg-black/60 text-white border border-white/15 opacity-0 group-hover:opacity-100 transition-opacity z-20 pointer-events-none">
                    <Maximize2 className="w-3.5 h-3.5" />
                  </div>

                  {/* Minimal Bottom Overlay */}
                  <div className="absolute bottom-0 inset-x-0 px-3 py-2 bg-gradient-to-t from-black/80 via-black/40 to-transparent flex items-center justify-between gap-2 z-10 pointer-events-none">
                    <div className="min-w-0">
                      <div className="text-[13px] font-medium text-white truncate">
                        {cam.camera_name}
                      </div>
                      <div className="text-[11px] text-slate-300 truncate">
                        <span className="font-mono">{cam.camera_id}</span> ·{' '}
                        {cam.zone_id || cam.location_name}
                      </div>
                    </div>
                    {(() => {
                      const pb = playbackStates[cam.camera_id];
                      if (cam.stream_status === 'quarantined') {
                        return (
                          <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium shrink-0 bg-purple-500/20 text-purple-300 border border-purple-400/30">
                            <span className="w-1.5 h-1.5 rounded-full bg-purple-400" />
                            Quarantined
                          </span>
                        );
                      }
                      if (cam.stream_status === 'offline' || pb === 'offline') {
                        return (
                          <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium shrink-0 bg-white/10 text-slate-300 border border-white/15">
                            <span className="w-1.5 h-1.5 rounded-full bg-slate-400" />
                            Offline
                          </span>
                        );
                      }
                      if (pb === 'playing') {
                        return (
                          <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium shrink-0 bg-emerald-500/20 text-emerald-300 border border-emerald-400/30">
                            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                            Live
                          </span>
                        );
                      }
                      if (pb === 'initialising' || pb === 'connecting' || pb === 'reconnecting') {
                        return (
                          <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium shrink-0 bg-blue-500/20 text-blue-200 border border-blue-400/30">
                            <span className="w-1.5 h-1.5 rounded-full bg-blue-400" />
                            Connecting
                          </span>
                        );
                      }
                      return (
                        <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium shrink-0 bg-amber-500/20 text-amber-200 border border-amber-400/30">
                          <span className="w-1.5 h-1.5 rounded-full bg-amber-400" />
                          Video unavailable
                        </span>
                      );
                    })()}
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {/* Expanded Camera Overlay */}
        {expandedCamera && (
          <>
            <div
              onClick={handleCloseExpandedCamera}
              className="fixed inset-0 z-40 bg-[#101828]/60 backdrop-blur-[2px]"
            />
            <div className="fixed inset-3 md:inset-6 z-50 flex flex-col bg-[#0B1220] border border-slate-700 rounded-[12px] overflow-hidden shadow-2xl">
              <div className="px-4 py-3 bg-[#101828] border-b border-slate-800 flex flex-wrap items-center justify-between gap-3 text-white">
                <div className="flex items-center gap-3 min-w-0">
                  <span className="px-2 py-0.5 rounded bg-white/10 text-white text-[12px] font-mono">
                    {expandedCamera.camera_id}
                  </span>
                  <div className="min-w-0">
                    <h3 className="text-[14px] font-semibold text-white truncate">
                      {expandedCamera.camera_name}
                    </h3>
                    <p className="text-[12px] text-slate-400 truncate">
                      {expandedCamera.location_name}
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-2">
                  <div className="flex items-center gap-1 bg-slate-800 border border-slate-700 rounded-[8px] px-1.5 py-1 text-[12px]">
                    <button
                      type="button"
                      onClick={handleZoomOut}
                      disabled={zoomLevel <= 1}
                      aria-label="Zoom out"
                      className="p-1 rounded hover:bg-slate-700 disabled:opacity-40 cursor-pointer"
                    >
                      <ZoomOut className="w-3.5 h-3.5" />
                    </button>
                    <span className="px-1.5 min-w-[44px] text-center sa-tabular">
                      {Math.round(zoomLevel * 100)}%
                    </span>
                    <button
                      type="button"
                      onClick={handleZoomIn}
                      disabled={zoomLevel >= 4}
                      aria-label="Zoom in"
                      className="p-1 rounded hover:bg-slate-700 disabled:opacity-40 cursor-pointer"
                    >
                      <ZoomIn className="w-3.5 h-3.5" />
                    </button>
                    {zoomLevel > 1 && (
                      <button
                        type="button"
                        onClick={handleZoomReset}
                        aria-label="Reset zoom"
                        className="p-1 rounded hover:bg-slate-700 text-slate-300 cursor-pointer"
                      >
                        <RotateCcw className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>

                  <button
                    type="button"
                    onClick={handleCloseExpandedCamera}
                    className="h-8 px-3 rounded-[8px] bg-white/10 hover:bg-white/20 text-[12px] font-medium inline-flex items-center gap-1.5 cursor-pointer"
                  >
                    <X className="w-4 h-4" />
                    <span>Close</span>
                  </button>
                </div>
              </div>

              <div
                onWheel={(e) => {
                  if (e.deltaY < 0) handleZoomIn();
                  else if (e.deltaY > 0) handleZoomOut();
                }}
                onClick={() => {
                  if (zoomLevel === 1) handleCloseExpandedCamera();
                }}
                className="relative flex-1 bg-[#0B1220] flex items-center justify-center overflow-auto"
              >
                <CameraMediaFeed
                  camera={expandedCamera}
                  zoomLevel={zoomLevel}
                  popOutOffsetClass="top-3 right-3"
                />

                {expandedCamera.latitude != null && expandedCamera.longitude != null && (
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      handleOpenCameraOnMap(expandedCamera);
                    }}
                    className="absolute bottom-3 left-3 flex items-center gap-1.5 px-3 py-1.5 bg-black/75 hover:bg-black/90 border border-white/15 rounded-[8px] text-[12px] text-white transition-colors cursor-pointer"
                  >
                    <MapPin className="w-3.5 h-3.5 text-emerald-400" />
                    <span>View on map</span>
                  </button>
                )}
              </div>
            </div>
          </>
        )}
      </div>
    );
  }

  // 2. CAMERA MANAGEMENT WORKSPACE
  const filteredCameras = cameras.filter((cam) => {
    if (!matchesCameraQuery(cam, searchQuery)) return false;
    if (filter === 'online') return cam.stream_status === 'online';
    if (filter === 'attention') return cam.stream_status !== 'online' || cam.active_track_count > 0;
    return true;
  });

  const adaptiveGridClass =
    filteredCameras.length === 1
      ? 'grid-cols-1 max-w-3xl'
      : filteredCameras.length === 2
      ? 'grid-cols-1 md:grid-cols-2'
      : 'grid-cols-1 md:grid-cols-2 xl:grid-cols-3';

  return (
    <div className="w-full flex flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-[24px] sm:text-[26px] font-semibold text-[#101828]">
            Camera management
          </h1>
          <p className="text-[14px] text-[#475467] mt-0.5">
            Manage registered camera nodes, device availability, and security quarantine.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {spotlightCamera && (
            <button
              type="button"
              onClick={() => setSpotlightCameraId(null)}
              className="h-9 px-3 inline-flex items-center gap-1.5 rounded-[8px] bg-[#175CD3] text-white text-[13px] font-medium cursor-pointer"
            >
              <Minimize2 className="w-4 h-4" />
              Exit spotlight
            </button>
          )}

          <div className="inline-flex items-center bg-white border border-[#E4E7EC] rounded-[8px] p-0.5 text-[12px]">
            {(
              [
                { id: 'all', label: `All (${cameras.length})` },
                { id: 'online', label: `Online (${onlineCount})` },
                { id: 'attention', label: 'Attention' },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setFilter(tab.id)}
                className={`px-3 py-1.5 rounded-[6px] font-medium transition-colors cursor-pointer ${
                  filter === tab.id
                    ? 'bg-[#175CD3] text-white'
                    : 'text-[#475467] hover:text-[#101828]'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <div className="inline-flex items-center bg-white border border-[#E4E7EC] rounded-[8px] p-0.5">
            <button
              type="button"
              onClick={() => setManagementViewMode('grid')}
              aria-label="Grid view"
              className={`p-1.5 rounded-[6px] cursor-pointer ${
                managementViewMode === 'grid'
                  ? 'bg-[#EFF6FF] text-[#175CD3]'
                  : 'text-[#667085] hover:text-[#101828]'
              }`}
            >
              <LayoutGrid className="w-4 h-4" />
            </button>
            <button
              type="button"
              onClick={() => setManagementViewMode('list')}
              aria-label="List view"
              className={`p-1.5 rounded-[6px] cursor-pointer ${
                managementViewMode === 'list'
                  ? 'bg-[#EFF6FF] text-[#175CD3]'
                  : 'text-[#667085] hover:text-[#101828]'
              }`}
            >
              <List className="w-4 h-4" />
            </button>
          </div>
        </div>
      </div>

      {filteredCameras.length === 0 ? (
        <div className="bg-white border border-[#E4E7EC] rounded-[12px] py-16 text-center text-[13px] text-[#667085]">
          No cameras match the current filter.
        </div>
      ) : spotlightCamera ? (
        <div className="flex flex-col gap-5">
          <div className="max-w-4xl">
            <CameraCard
              camera={spotlightCamera}
              isSelected={true}
              onSelect={(cam) => setSelectedCamera(cam)}
              onFocus={() => setSpotlightCameraId(null)}
              onQuarantine={(cam) => setConfirmAction({ type: 'quarantine', camera: cam })}
              onRelease={(cam) => setConfirmAction({ type: 'release', camera: cam })}
            />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {cameras
              .filter((c) => c.camera_id !== spotlightCamera.camera_id)
              .map((cam) => (
                <CameraCard
                  key={cam.camera_id}
                  camera={cam}
                  isSelected={selectedCamera?.camera_id === cam.camera_id}
                  onSelect={(c) => setSelectedCamera(c)}
                  onFocus={(c) => setSpotlightCameraId(c.camera_id)}
                  onQuarantine={(c) => setConfirmAction({ type: 'quarantine', camera: c })}
                  onRelease={(c) => setConfirmAction({ type: 'release', camera: c })}
                />
              ))}
          </div>
        </div>
      ) : managementViewMode === 'list' ? (
        <div className="bg-white border border-[#E4E7EC] rounded-[12px] overflow-x-auto">
          <table className="w-full text-left border-collapse min-w-[740px]">
            <thead>
              <tr className="bg-[#E8EFF7] border-b border-[#D9E2EC] text-[13px] font-semibold text-[#10365B]">
                <th className="py-3 px-4">Camera</th>
                <th className="py-3 px-4">Camera ID</th>
                <th className="py-3 px-4">Zone</th>
                <th className="py-3 px-4">Device status</th>
                <th className="py-3 px-4">Performance</th>
                <th className="py-3 px-4">Last seen</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E4E7EC] text-[13px]">
              {filteredCameras.map((cam) => (
                <tr key={cam.camera_id} className="hover:bg-[#F7F9FC]">
                  <td className="py-3 px-4 font-medium text-[#101828]">{cam.camera_name}</td>
                  <td className="py-3 px-4 font-mono text-[12px] text-[#475467]">{cam.camera_id}</td>
                  <td className="py-3 px-4 text-[#475467]">
                    {cam.zone_id || cam.location_name}
                  </td>
                  <td className="py-3 px-4 capitalize text-[#344054]">{cam.stream_status}</td>
                  <td className="py-3 px-4 text-[#475467] sa-tabular">
                    {cam.fps !== null ? `${cam.fps.toFixed(1)} FPS` : 'Unavailable'}
                  </td>
                  <td className="py-3 px-4 text-[#475467] sa-tabular">
                    {cam.last_frame_at || cam.latest_event_time
                      ? new Date(cam.last_frame_at || cam.latest_event_time!).toLocaleTimeString()
                      : 'Unavailable'}
                  </td>
                  <td className="py-3 px-4 text-right">
                    {cam.stream_status === 'quarantined' ? (
                      <button
                        type="button"
                        onClick={() => setConfirmAction({ type: 'release', camera: cam })}
                        className="h-7 px-2.5 rounded-[6px] border border-[#ABEFC6] bg-[#ECFDF3] text-[#067647] text-[12px] font-medium cursor-pointer"
                      >
                        Release
                      </button>
                    ) : (
                      <button
                        type="button"
                        onClick={() => setConfirmAction({ type: 'quarantine', camera: cam })}
                        className="h-7 px-2.5 rounded-[6px] border border-[#FECDCA] bg-[#FEF3F2] text-[#B42318] text-[12px] font-medium cursor-pointer"
                      >
                        Quarantine
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className={`grid gap-4 ${adaptiveGridClass}`}>
          {filteredCameras.map((cam) => (
            <CameraCard
              key={cam.camera_id}
              camera={cam}
              isSelected={selectedCamera?.camera_id === cam.camera_id}
              onSelect={(c) => setSelectedCamera(c)}
              onFocus={(c) => setSpotlightCameraId(c.camera_id)}
              onQuarantine={(c) => setConfirmAction({ type: 'quarantine', camera: c })}
              onRelease={(c) => setConfirmAction({ type: 'release', camera: c })}
            />
          ))}
        </div>
      )}

      {/* Quarantine / Release Confirmation Modal */}
      {confirmAction && (
        <div
          role="dialog"
          aria-modal="true"
          onClick={() => !actionBusy && setConfirmAction(null)}
          className="fixed inset-0 z-50 bg-[#101828]/40 backdrop-blur-[2px] flex items-center justify-center p-4"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-md bg-white border border-[#E4E7EC] rounded-[12px] shadow-xl p-6 space-y-4 text-[#101828]"
          >
            <div className="flex items-start gap-3">
              <div
                className={`w-10 h-10 rounded-full flex items-center justify-center shrink-0 ${
                  confirmAction.type === 'quarantine'
                    ? 'bg-[#FEF3F2] text-[#B42318]'
                    : 'bg-[#ECFDF3] text-[#067647]'
                }`}
              >
                {confirmAction.type === 'quarantine' ? (
                  <ShieldOff className="w-5 h-5" />
                ) : (
                  <ShieldAlert className="w-5 h-5" />
                )}
              </div>
              <div>
                <h3 className="text-[16px] font-semibold">
                  {confirmAction.type === 'quarantine'
                    ? `Quarantine ${confirmAction.camera.camera_name}?`
                    : `Release ${confirmAction.camera.camera_name} from quarantine?`}
                </h3>
                <p className="text-[13px] text-[#475467] mt-1 leading-relaxed">
                  {confirmAction.type === 'quarantine'
                    ? 'This will isolate the camera node and suspend its video feed until an authorised operator releases it.'
                    : 'This will lift the quarantine restriction and allow the camera feed to resume.'}
                </p>
              </div>
            </div>

            <div className="flex items-center justify-end gap-2.5 pt-2">
              <button
                type="button"
                disabled={actionBusy}
                onClick={() => setConfirmAction(null)}
                className="h-9 px-4 rounded-[8px] border border-[#E4E7EC] bg-white hover:bg-[#F7F9FC] text-[13px] font-medium text-[#344054] cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={actionBusy}
                onClick={handleConfirmSecurityAction}
                className={`h-9 px-4 rounded-[8px] text-white text-[13px] font-medium cursor-pointer disabled:opacity-60 ${
                  confirmAction.type === 'quarantine'
                    ? 'bg-[#B42318] hover:bg-[#912018]'
                    : 'bg-[#067647] hover:bg-[#055E39]'
                }`}
              >
                {actionBusy
                  ? 'Applying…'
                  : confirmAction.type === 'quarantine'
                  ? 'Confirm quarantine'
                  : 'Confirm release'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
