import React, { useState, useEffect } from 'react';
import { useCommandCenter } from '../context/CommandCenterContext';
import { CameraCard } from './CameraCard';
import { matchesCameraQuery, type CameraCardData } from '../types/camera';
import { isRenderableImageUri } from '../services/api';
import {
  ExternalLink,
  MapPin,
  Maximize2,
  Minimize2,
  Radio,
  RotateCcw,
  Search,
  Video,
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

export const CameraGrid: React.FC<CameraGridProps> = ({
  is2x2Mode = false,
  onOpenMap,
  searchQuery = '',
  onClearSearch,
}) => {
  const {
    cameras,
    camerasSource,
    selectedCamera,
    setSelectedCamera,
    quarantineCamera,
    releaseCameraQuarantine,
  } = useCommandCenter();
  const [filter, setFilter] = useState<'all' | 'online' | 'attention'>('all');
  const [spotlightCamera, setSpotlightCamera] = useState<CameraCardData | null>(null);
  const [expandedCamera, setExpandedCamera] = useState<CameraCardData | null>(null);
  const [zoomLevel, setZoomLevel] = useState(1);

  const handleOpenExpandedCamera = (cam: CameraCardData) => {
    setSelectedCamera(cam);
    setZoomLevel(1);
    setExpandedCamera(cam);
  };

  const handleCloseExpandedCamera = () => {
    setExpandedCamera(null);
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

  const handleQuarantine = async (cam: CameraCardData) => {
    await quarantineCamera(cam.camera_id, 'Manual quarantine from Command Center');
  };

  const handleRelease = async (cam: CameraCardData) => {
    await releaseCameraQuarantine(cam.camera_id);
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

  if (is2x2Mode) {
    const hasSearch = searchQuery.trim().length > 0;
    const visibleCameras = hasSearch
      ? cameras.filter((cam) => matchesCameraQuery(cam, searchQuery))
      : cameras.slice(0, 4);

    return (
      <>
        {visibleCameras.length === 0 ? (
          <div className="w-full py-12 px-4 bg-white border border-slate-200 rounded-2xl shadow-xs flex flex-col items-center justify-center text-center gap-3">
            <div className="w-10 h-10 rounded-full bg-[#F8FAFC] border border-slate-200 flex items-center justify-center text-slate-400">
              {hasSearch ? <Search className="w-5 h-5" /> : <Radio className="w-5 h-5" />}
            </div>
            <div>
              <p className="text-sm font-bold text-[#0F172A] font-heading">
                {hasSearch
                  ? `No cameras match "${searchQuery}"`
                  : 'NO LIVE SIGNAL — Awaiting camera nodes'}
              </p>
              <p className="text-xs text-slate-500 mt-0.5">
                {hasSearch
                  ? 'Try searching by camera ID (e.g. CAM-MOBILE-01), name, or zone.'
                  : 'Connect an Edge Camera Node or ingest CV events to register live camera feeds.'}
              </p>
            </div>
            {hasSearch && onClearSearch && (
              <button
                type="button"
                onClick={onClearSearch}
                className="px-3 py-1.5 text-xs font-semibold rounded-lg bg-[#C2410C] hover:bg-[#9A3412] text-white transition-colors cursor-pointer"
              >
                Clear Search
              </button>
            )}
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 w-full h-full">
            {visibleCameras.map((cam) => {
              const isSelected = selectedCamera?.camera_id === cam.camera_id;
              const hasSnapshot = isRenderableImageUri(cam.thumbnail_url);
              return (
                <div
                  key={cam.camera_id}
                  onClick={() => handleOpenExpandedCamera(cam)}
                  title={`Click to expand ${cam.camera_id}`}
                  className={`relative aspect-video rounded-xl overflow-hidden bg-slate-950 border transition-all duration-300 cursor-pointer group shadow-[0_6px_20px_rgba(15,23,42,0.12)] hover:shadow-[0_14px_30px_rgba(29,78,216,0.2)] hover:-translate-y-1 ${
                    isSelected
                      ? 'border-[#1D4ED8] ring-2 ring-[#1D4ED8]/40'
                      : 'border-slate-200 hover:border-[#1D4ED8]/60'
                  }`}
                >
                  {hasSnapshot ? (
                    <img
                      src={cam.thumbnail_url}
                      alt={cam.camera_name}
                      className="w-full h-full object-cover transition-transform duration-300 group-hover:scale-102"
                    />
                  ) : (
                    <div className="w-full h-full flex flex-col items-center justify-center bg-slate-950 text-slate-400 gap-2 px-4 text-center">
                      <Radio className="w-7 h-7 text-blue-400/80" />
                      <div className="text-xs font-mono font-semibold text-slate-200">
                        NO LIVE SIGNAL
                      </div>
                      <div className="text-[11px] font-mono text-slate-400">
                        {cam.camera_name} • {cam.zone_id || cam.location_name}
                      </div>
                      {cam.is_edge_node && cam.edge_node_url && (
                        <a
                          href={cam.edge_node_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          onClick={(e) => e.stopPropagation()}
                          className="mt-1 inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-[#1D4ED8] hover:bg-[#1E40AF] text-white text-[11px] font-mono font-semibold transition-colors z-20"
                        >
                          <ExternalLink className="w-3.5 h-3.5" />
                          Open Edge Node
                        </a>
                      )}
                    </div>
                  )}

                  <div className="absolute inset-0 bg-gradient-to-t from-black/80 via-transparent to-black/20 pointer-events-none" />

                  {/* Top-left Edge Sync badge if applicable */}
                  {cam.is_edge_node && (
                    <div className="absolute top-2.5 left-2.5 px-2 py-0.5 rounded-md bg-blue-600/90 text-white text-[10px] font-mono font-bold border border-blue-400/40 z-10">
                      EDGE LIVE SYNC • {cam.zone_id || 'ZONE-ENTRY-A'}
                    </div>
                  )}

                  {/* Expand hint icon on hover */}
                  <div className="absolute top-2.5 right-2.5 p-1.5 rounded-lg bg-black/55 text-white/90 border border-white/15 opacity-0 group-hover:opacity-100 transition-opacity z-10 pointer-events-none">
                    <Maximize2 className="w-3.5 h-3.5" />
                  </div>

                  {/* Camera ID & status overlay */}
                  <div className="absolute bottom-2 left-2.5 right-2.5 flex items-center justify-between gap-2 z-10 select-none">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-mono font-bold text-white tracking-wide drop-shadow-sm">
                        {cam.camera_id}
                      </span>
                      <span className="flex items-center gap-1.5 text-[11px] font-mono text-zinc-300">
                        <span
                          className={`w-1.5 h-1.5 rounded-full ${
                            cam.stream_status === 'online'
                              ? 'bg-emerald-400 animate-pulse'
                              : cam.stream_status === 'quarantined'
                              ? 'bg-purple-400'
                              : 'bg-amber-400'
                          }`}
                        />
                        {cam.stream_status.toUpperCase()}
                      </span>
                    </div>
                    <span className="text-[10px] font-mono text-slate-300">
                      {cam.latest_event_type.replace(/_/g, ' ')}
                    </span>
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
              className="fixed inset-0 z-40 bg-slate-950/60 backdrop-blur-xs transition-opacity"
            />
            <div className="fixed inset-3 md:inset-6 z-50 flex flex-col bg-slate-950 border border-slate-700 rounded-2xl overflow-hidden shadow-2xl">
              {/* Top Bar */}
              <div className="px-4 py-3 bg-slate-900/95 border-b border-slate-800 flex flex-wrap items-center justify-between gap-3 text-white">
                <div className="flex items-center gap-3 min-w-0">
                  <span className="px-2 py-0.5 rounded bg-white text-slate-950 text-xs font-mono font-bold">
                    {expandedCamera.camera_id}
                  </span>
                  <div className="min-w-0">
                    <h3 className="text-sm font-bold text-white truncate">
                      {expandedCamera.camera_name}
                    </h3>
                    <div className="text-[11px] font-mono text-slate-400 truncate flex items-center gap-2">
                      <span>{expandedCamera.location_name}</span>
                      {expandedCamera.latitude != null && expandedCamera.longitude != null && (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            handleOpenCameraOnMap(expandedCamera);
                          }}
                          title="Open coordinates on Map View"
                          className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-500/15 hover:bg-emerald-500/30 border border-emerald-500/30 text-emerald-300 hover:text-emerald-200 font-semibold transition-colors cursor-pointer"
                        >
                          <MapPin className="w-3 h-3 shrink-0" />
                          <span>
                            {expandedCamera.latitude.toFixed(4)}°, {expandedCamera.longitude.toFixed(4)}°
                          </span>
                        </button>
                      )}
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-2 sm:gap-3 text-xs font-mono">
                  {expandedCamera.is_edge_node && expandedCamera.edge_node_url && (
                    <a
                      href={expandedCamera.edge_node_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-[#1D4ED8] hover:bg-[#1E40AF] text-white font-semibold transition-colors"
                    >
                      <ExternalLink className="w-3.5 h-3.5" />
                      Open Edge Node
                    </a>
                  )}

                  <span className="hidden sm:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                    <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
                    {expandedCamera.stream_status.toUpperCase()}
                  </span>
                  <span className="hidden lg:inline text-slate-300">
                    {expandedCamera.fps !== null ? `${expandedCamera.fps} FPS` : 'N/A FPS'}
                    {expandedCamera.resolution_width && expandedCamera.resolution_height
                      ? ` • ${expandedCamera.resolution_width}×${expandedCamera.resolution_height}`
                      : ''}
                  </span>
                  <span className="hidden lg:inline text-slate-300">
                    {expandedCamera.active_track_count} TRACKS
                  </span>

                  {/* Zoom Controls */}
                  <div className="flex items-center gap-1 bg-slate-800 border border-slate-700 rounded-lg p-0.5">
                    <button
                      onClick={handleZoomOut}
                      disabled={zoomLevel <= 1}
                      title="Zoom out"
                      className="p-1.5 rounded-md hover:bg-slate-700 disabled:opacity-40 disabled:cursor-not-allowed text-slate-200 transition-colors cursor-pointer"
                    >
                      <ZoomOut className="w-3.5 h-3.5" />
                    </button>
                    <span className="px-1.5 text-[11px] font-bold text-slate-200 min-w-[44px] text-center">
                      {Math.round(zoomLevel * 100)}%
                    </span>
                    <button
                      onClick={handleZoomIn}
                      disabled={zoomLevel >= 4}
                      title="Zoom in"
                      className="p-1.5 rounded-md hover:bg-slate-700 disabled:opacity-40 disabled:cursor-not-allowed text-slate-200 transition-colors cursor-pointer"
                    >
                      <ZoomIn className="w-3.5 h-3.5" />
                    </button>
                    {zoomLevel > 1 && (
                      <button
                        onClick={handleZoomReset}
                        title="Reset zoom"
                        className="p-1.5 rounded-md hover:bg-slate-700 text-slate-300 transition-colors cursor-pointer border-l border-slate-700"
                      >
                        <RotateCcw className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>

                  <button
                    onClick={handleCloseExpandedCamera}
                    title="Close camera (Esc)"
                    className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#C2410C] hover:bg-[#9A3412] text-white border border-[#C2410C] transition-colors cursor-pointer font-semibold"
                  >
                    <X className="w-4 h-4" />
                    <span className="hidden sm:inline">Close</span>
                  </button>
                </div>
              </div>

              {/* Expanded Camera Feed */}
              <div
                onWheel={(e) => {
                  if (e.deltaY < 0) handleZoomIn();
                  else if (e.deltaY > 0) handleZoomOut();
                }}
                onClick={() => {
                  if (zoomLevel === 1) handleCloseExpandedCamera();
                }}
                title={
                  zoomLevel === 1
                    ? 'Scroll to zoom, or click feed / press Esc to close'
                    : 'Scroll or use zoom controls to adjust'
                }
                className="relative flex-1 bg-black flex items-center justify-center overflow-auto cursor-zoom-in"
              >
                {isRenderableImageUri(expandedCamera.thumbnail_url) ? (
                  <img
                    src={expandedCamera.thumbnail_url}
                    alt={expandedCamera.camera_name}
                    style={{ transform: `scale(${zoomLevel})` }}
                    className="w-full h-full object-contain transition-transform duration-200 origin-center"
                  />
                ) : (
                  <div className="flex flex-col items-center justify-center text-slate-400 gap-3 p-6 text-center">
                    <Radio className="w-10 h-10 text-blue-400" />
                    <div className="text-sm font-mono font-bold text-slate-200">
                      NO LIVE SIGNAL / NO FRAME SNAPSHOT AVAILABLE
                    </div>
                    <p className="text-xs text-slate-400 max-w-md">
                      Latest ingested events with image snapshots or frame previews will render here automatically.
                    </p>
                    {expandedCamera.is_edge_node && expandedCamera.edge_node_url && (
                      <a
                        href={expandedCamera.edge_node_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        onClick={(e) => e.stopPropagation()}
                        className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#1D4ED8] hover:bg-[#1E40AF] text-white text-xs font-mono font-semibold transition-colors"
                      >
                        <ExternalLink className="w-4 h-4" />
                        Open Edge Camera Node ({expandedCamera.camera_id})
                      </a>
                    )}
                  </div>
                )}

                {expandedCamera.latitude != null && expandedCamera.longitude != null && (
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      handleOpenCameraOnMap(expandedCamera);
                    }}
                    title="Open coordinates on Map View"
                    className="absolute bottom-3 left-3 flex items-center gap-1.5 px-2.5 py-1.5 bg-black/80 hover:bg-emerald-950/90 border border-emerald-400/30 hover:border-emerald-400/70 rounded-lg font-mono text-[11px] text-emerald-300 hover:text-emerald-200 transition-colors cursor-pointer shadow-lg"
                  >
                    <MapPin className="w-3.5 h-3.5 text-emerald-400" />
                    <span>
                      GPS: {expandedCamera.latitude.toFixed(4)}°, {expandedCamera.longitude.toFixed(4)}° • View on Map
                    </span>
                  </button>
                )}
                <div className="absolute bottom-3 right-3 px-2.5 py-1 bg-black/70 border border-white/15 rounded-lg font-mono text-[10px] text-slate-300 pointer-events-none">
                  Scroll to zoom ({Math.round(zoomLevel * 100)}%) • Esc to close
                </div>
              </div>
            </div>
          </>
        )}
      </>
    );
  }

  const filteredCameras = cameras.filter((cam) => {
    if (!matchesCameraQuery(cam, searchQuery)) return false;
    if (filter === 'online') return cam.stream_status === 'online';
    if (filter === 'attention') return cam.stream_status !== 'online' || cam.active_track_count > 0;
    return true;
  });

  return (
    <div className="flex flex-col h-full bg-white border border-slate-200/90 rounded-2xl overflow-hidden shadow-[0_10px_30px_-5px_rgba(0,0,0,0.06),0_4px_12px_-2px_rgba(0,0,0,0.04)] hover:shadow-[0_16px_36px_-6px_rgba(0,0,0,0.09),0_6px_16px_-3px_rgba(0,0,0,0.05)] transition-all duration-300">
      {/* Header bar for Camera Wall */}
      <div className="px-4 py-3 bg-[#F8FAFC] border-b border-slate-200 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Video className="w-4 h-4 text-[#1D4ED8]" />
          <h3 className="text-sm font-bold text-[#0F172A] uppercase tracking-wider font-heading">
            Live Camera Matrix ({filteredCameras.length}/{cameras.length})
          </h3>
          <span className="px-2 py-0.5 rounded bg-slate-200/80 text-slate-700 text-[10px] font-mono">
            SOURCE: {camerasSource.toUpperCase()}
          </span>
        </div>

        {/* View and filter controls */}
        <div className="flex items-center gap-2">
          {spotlightCamera && (
            <button
              onClick={() => setSpotlightCamera(null)}
              className="flex items-center gap-1.5 px-2.5 py-1 text-xs rounded-lg bg-[#C2410C] hover:bg-[#9A3412] text-white border border-[#C2410C] transition-colors font-medium cursor-pointer"
            >
              <Minimize2 className="w-3.5 h-3.5" />
              Exit Spotlight
            </button>
          )}

          <div className="flex items-center bg-slate-200/70 border border-slate-300 rounded-lg p-0.5 text-xs font-mono">
            <button
              onClick={() => setFilter('all')}
              className={`px-2.5 py-1 rounded-md transition-colors cursor-pointer ${
                filter === 'all'
                  ? 'bg-[#1D4ED8] text-white font-bold shadow-2xs'
                  : 'text-slate-600 hover:text-[#0F172A]'
              }`}
            >
              ALL
            </button>
            <button
              onClick={() => setFilter('online')}
              className={`px-2.5 py-1 rounded-md transition-colors cursor-pointer ${
                filter === 'online'
                  ? 'bg-emerald-600 text-white font-bold shadow-2xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              ONLINE
            </button>
            <button
              onClick={() => setFilter('attention')}
              className={`px-2.5 py-1 rounded-md transition-colors cursor-pointer ${
                filter === 'attention'
                  ? 'bg-amber-600 text-white font-bold shadow-2xs'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              ACTIVE EVENTS
            </button>
          </div>
        </div>
      </div>

      {/* Main Grid Content */}
      <div className="p-4 flex-1 overflow-y-auto">
        {filteredCameras.length === 0 ? (
          <div className="h-48 flex flex-col items-center justify-center text-slate-500 text-xs gap-2">
            <Radio className="w-6 h-6 text-slate-400" />
            <span>No cameras match the current filter.</span>
          </div>
        ) : spotlightCamera ? (
          <div className="flex flex-col gap-4">
            <div className="w-full">
              <CameraCard
                camera={spotlightCamera}
                isSelected={true}
                onSelect={(cam) => setSelectedCamera(cam)}
                onFocus={() => setSpotlightCamera(null)}
                onQuarantine={handleQuarantine}
                onRelease={handleRelease}
              />
            </div>
            <div className="border-t border-slate-200 pt-3">
              <h4 className="text-xs font-mono uppercase text-slate-500 mb-2">
                Secondary Feeds
              </h4>
              <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-3">
                {cameras
                  .filter((c) => c.camera_id !== spotlightCamera.camera_id)
                  .map((cam) => (
                    <CameraCard
                      key={cam.camera_id}
                      camera={cam}
                      isSelected={selectedCamera?.camera_id === cam.camera_id}
                      onSelect={(c) => setSelectedCamera(c)}
                      onFocus={(c) => setSpotlightCamera(c)}
                      onQuarantine={handleQuarantine}
                      onRelease={handleRelease}
                    />
                  ))}
              </div>
            </div>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
            {filteredCameras.map((cam) => (
              <CameraCard
                key={cam.camera_id}
                camera={cam}
                isSelected={selectedCamera?.camera_id === cam.camera_id}
                onSelect={(c) => setSelectedCamera(c)}
                onFocus={(c) => setSpotlightCamera(c)}
                onQuarantine={handleQuarantine}
                onRelease={handleRelease}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
