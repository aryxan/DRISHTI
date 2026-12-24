import React, { useState } from 'react';
import type { CameraCardData } from '../types/camera';
import {
  Camera,
  Eye,
  AlertCircle,
  Maximize2,
  Zap,
  ExternalLink,
  ShieldOff,
  Radio,
} from 'lucide-react';
import { isRenderableImageUri } from '../services/api';

interface CameraCardProps {
  camera: CameraCardData;
  isSelected?: boolean;
  onSelect?: (camera: CameraCardData) => void;
  onFocus?: (camera: CameraCardData) => void;
  onQuarantine?: (camera: CameraCardData) => void;
  onRelease?: (camera: CameraCardData) => void;
}

export const CameraCard: React.FC<CameraCardProps> = ({
  camera,
  isSelected = false,
  onSelect,
  onFocus,
  onQuarantine,
  onRelease,
}) => {
  const [imgError, setImgError] = useState(false);

  const getStatusBadge = () => {
    switch (camera.stream_status) {
      case 'online':
        return (
          <span className="flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold bg-emerald-50 text-emerald-800 border border-emerald-300 shadow-2xs">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-600 animate-pulse" />
            LIVE
          </span>
        );
      case 'degraded':
        return (
          <span className="flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold bg-amber-50 text-amber-800 border border-amber-300 shadow-2xs">
            <span className="w-1.5 h-1.5 rounded-full bg-amber-600" />
            DEGRADED
          </span>
        );
      case 'quarantined':
        return (
          <span className="flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold bg-purple-50 text-purple-800 border border-purple-300 shadow-2xs">
            <span className="w-1.5 h-1.5 rounded-full bg-purple-600" />
            QUARANTINED
          </span>
        );
      case 'offline':
      default:
        return (
          <span className="flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold bg-red-50 text-red-800 border border-red-300 shadow-2xs">
            <span className="w-1.5 h-1.5 rounded-full bg-red-600" />
            OFFLINE
          </span>
        );
    }
  };

  const formattedEventTime = camera.latest_event_time
    ? new Date(camera.latest_event_time).toLocaleTimeString('en-US', {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        hour12: false,
      })
    : 'Awaiting';

  const hasRenderableSnapshot = !imgError && isRenderableImageUri(camera.thumbnail_url);

  return (
    <div
      onClick={() => onSelect?.(camera)}
      className={`group relative bg-white border rounded-2xl overflow-hidden transition-all duration-300 cursor-pointer flex flex-col shadow-[0_4px_16px_rgba(0,0,0,0.06)] hover:shadow-[0_12px_28px_rgba(0,0,0,0.12)] hover:-translate-y-1 ${
        isSelected
          ? 'border-slate-900 ring-2 ring-slate-900/25 shadow-lg bg-slate-50'
          : 'border-slate-200/90 hover:border-slate-300 hover:bg-slate-50/50'
      }`}
    >
      {/* Video Viewport Area */}
      <div className="relative aspect-video w-full bg-slate-950 overflow-hidden">
        {camera.stream_status === 'offline' || camera.stream_status === 'quarantined' ? (
          <div className="w-full h-full flex flex-col items-center justify-center bg-slate-900 text-slate-400 gap-2 px-4 text-center">
            <AlertCircle
              className={`w-8 h-8 ${
                camera.stream_status === 'quarantined' ? 'text-purple-400' : 'text-red-500'
              }`}
            />
            <span
              className={`text-xs font-mono uppercase tracking-wider font-bold ${
                camera.stream_status === 'quarantined' ? 'text-purple-300' : 'text-red-400'
              }`}
            >
              {camera.stream_status === 'quarantined'
                ? 'CAMERA QUARANTINED'
                : 'NO SIGNAL / STREAM OFFLINE'}
            </span>
          </div>
        ) : hasRenderableSnapshot ? (
          <>
            <img
              src={camera.thumbnail_url}
              alt={camera.camera_name}
              onError={() => setImgError(true)}
              className="w-full h-full object-cover transition-transform duration-500 group-hover:scale-105"
            />
            <div className="absolute inset-0 bg-gradient-to-t from-black/60 via-transparent to-black/40 pointer-events-none" />
          </>
        ) : (
          <div className="w-full h-full flex flex-col items-center justify-center bg-slate-950 text-slate-400 gap-2 px-4 text-center">
            <Radio className="w-7 h-7 text-blue-400/80" />
            <span className="text-[11px] font-mono uppercase tracking-wider text-slate-300 font-semibold">
              NO LIVE SIGNAL / AWAITING FRAME
            </span>
            {camera.is_edge_node && camera.edge_node_url && (
              <a
                href={camera.edge_node_url}
                target="_blank"
                rel="noopener noreferrer"
                onClick={(e) => e.stopPropagation()}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-blue-600 hover:bg-blue-700 text-white text-[11px] font-mono font-semibold transition-colors"
              >
                <ExternalLink className="w-3 h-3" />
                Open Edge Node
              </a>
            )}
          </div>
        )}

        {/* Viewport Top Overlay: Name & Stream Status */}
        <div className="absolute top-2.5 inset-x-2.5 flex items-center justify-between z-10">
          <div className="flex items-center gap-1.5 px-2.5 py-1 bg-black/75 backdrop-blur-xs border border-white/20 rounded-md text-xs font-mono text-white">
            <Camera className="w-3.5 h-3.5 text-slate-300" />
            <span className="font-semibold truncate max-w-[140px]">{camera.camera_id}</span>
          </div>
          <div className="flex items-center gap-1.5">
            {getStatusBadge()}
            {onFocus && (
              <button
                onClick={(e) => {
                  e.stopPropagation();
                  onFocus(camera);
                }}
                className="p-1 bg-black/75 hover:bg-black/90 text-white/80 hover:text-white border border-white/20 rounded-md transition-colors cursor-pointer"
                title="Spotlight Camera"
              >
                <Maximize2 className="w-3 h-3" />
              </button>
            )}
          </div>
        </div>

        {/* Viewport Bottom Overlay: Live Telemetry (FPS, Resolution, Tracks) */}
        <div className="absolute bottom-2 inset-x-2.5 flex items-center justify-between text-[10px] font-mono text-slate-200 z-10">
          <div className="flex items-center gap-2 px-2 py-0.5 bg-black/75 backdrop-blur-xs rounded-md border border-white/20">
            <span className="text-emerald-400 font-semibold">
              {camera.fps !== null ? `${camera.fps.toFixed(1)} FPS` : 'N/A FPS'}
            </span>
            <span className="text-slate-400">|</span>
            <span>
              {camera.resolution_width && camera.resolution_height
                ? `${camera.resolution_width}x${camera.resolution_height}`
                : camera.zone_id || 'LIVE NODE'}
            </span>
          </div>

          <div className="flex items-center gap-1 px-2 py-0.5 bg-black/75 backdrop-blur-xs rounded-md border border-white/20">
            <Eye className="w-3 h-3 text-slate-300" />
            <span className="text-white font-bold">{camera.active_track_count}</span>
            <span className="text-slate-300 text-[9px]">TRACKS</span>
          </div>
        </div>
      </div>

      {/* Card Metadata Footer */}
      <div className="p-3.5 bg-slate-100 border-t border-slate-200 flex flex-col gap-1.5 flex-1 justify-between">
        <div>
          <div className="flex items-center justify-between gap-2">
            <h4 className="text-xs font-bold text-slate-900 truncate group-hover:text-slate-700 transition-colors">
              {camera.camera_name}
            </h4>
            {camera.is_edge_node && (
              <span className="px-1.5 py-0.5 rounded bg-blue-100 text-blue-800 border border-blue-200 text-[9px] font-mono font-bold shrink-0">
                EDGE SYNC
              </span>
            )}
          </div>
          <div className="text-[11px] text-slate-500 truncate flex items-center gap-1 mt-0.5">
            <span className="w-1.5 h-1.5 rounded-full bg-slate-400 inline-block" />
            {camera.location_name}
          </div>
        </div>

        {/* Latest Event Pill & Actions */}
        <div className="pt-2 border-t border-slate-200/80 flex items-center justify-between text-[10px] gap-2">
          <div className="flex items-center gap-1 text-slate-600 font-mono min-w-0">
            <Zap className="w-3 h-3 text-amber-600 shrink-0" />
            <span className="text-slate-700 capitalize font-medium truncate">
              {camera.latest_event_type.replace(/_/g, ' ')}
            </span>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <span className="text-slate-500 font-mono">{formattedEventTime}</span>
            {onQuarantine && camera.stream_status !== 'quarantined' && (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onQuarantine(camera);
                }}
                title="Quarantine camera via backend security API"
                className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-red-50 hover:bg-red-100 text-red-700 border border-red-200 font-mono font-semibold cursor-pointer transition-colors"
              >
                <ShieldOff className="w-3 h-3" />
                Quarantine
              </button>
            )}
            {onRelease && camera.stream_status === 'quarantined' && (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onRelease(camera);
                }}
                title="Release camera quarantine"
                className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-50 hover:bg-emerald-100 text-emerald-700 border border-emerald-200 font-mono font-semibold cursor-pointer transition-colors"
              >
                Release
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
