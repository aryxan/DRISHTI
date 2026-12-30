import React, { useEffect, useRef, useState } from 'react';
import type { CameraCardData } from '../types/camera';
import { CameraMediaFeed } from './CameraMediaFeed';
import {
  Camera,
  CheckCircle2,
  Maximize2,
  MoreVertical,
  ShieldAlert,
  ShieldOff,
} from 'lucide-react';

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
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onOutside = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    };
    if (menuOpen) document.addEventListener('mousedown', onOutside);
    return () => document.removeEventListener('mousedown', onOutside);
  }, [menuOpen]);

  const deviceStatusBadge = (() => {
    switch (camera.stream_status) {
      case 'online':
        return (
          <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium bg-[#ECFDF3] text-[#067647] border border-[#ABEFC6]">
            <span className="w-1.5 h-1.5 rounded-full bg-[#067647]" />
            Online
          </span>
        );
      case 'degraded':
        return (
          <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium bg-[#FFFAEB] text-[#B54708] border border-[#FEDF89]">
            <span className="w-1.5 h-1.5 rounded-full bg-[#B54708]" />
            Degraded
          </span>
        );
      case 'quarantined':
        return (
          <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium bg-[#F4F3FF] text-[#5925DC] border border-[#D9D6FE]">
            <span className="w-1.5 h-1.5 rounded-full bg-[#5925DC]" />
            Quarantined
          </span>
        );
      case 'offline':
      default:
        return (
          <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[11px] font-medium bg-[#FEF3F2] text-[#B42318] border border-[#FECDCA]">
            <span className="w-1.5 h-1.5 rounded-full bg-[#B42318]" />
            Offline
          </span>
        );
    }
  })();

  const formattedLastComm = camera.last_frame_at || camera.latest_event_time
    ? new Date(camera.last_frame_at || camera.latest_event_time!).toLocaleTimeString(undefined, {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
      })
    : 'No recent activity';

  const hasActions = Boolean(
    (onQuarantine && camera.stream_status !== 'quarantined') ||
      (onRelease && camera.stream_status === 'quarantined')
  );

  return (
    <div
      onClick={() => onSelect?.(camera)}
      className={`group relative bg-white border rounded-[12px] overflow-hidden transition-colors duration-150 cursor-pointer flex flex-col ${
        isSelected
          ? 'border-[#175CD3] ring-2 ring-[#175CD3]/15'
          : 'border-[#E4E7EC] hover:border-[#D0D5DD]'
      }`}
    >
      {/* Video Viewport Area */}
      <div className="relative aspect-video w-full bg-[#0B1220] overflow-hidden">
        {camera.stream_status === 'offline' || camera.stream_status === 'quarantined' ? (
          <div className="w-full h-full flex flex-col items-center justify-center bg-[#0B1220] text-[#98A2B3] gap-1.5 px-4 text-center">
            {camera.stream_status === 'quarantined' ? (
              <ShieldAlert className="w-6 h-6 text-[#D9D6FE]" />
            ) : (
              <Camera className="w-6 h-6 text-[#98A2B3]" />
            )}
            <span className="text-[13px] font-medium text-white">
              {camera.stream_status === 'quarantined' ? 'Camera quarantined' : 'Camera offline'}
            </span>
            <span className="text-[12px] text-[#98A2B3]">
              {camera.camera_name}
            </span>
          </div>
        ) : (
          <CameraMediaFeed camera={camera} popOutOffsetClass="top-2.5 right-10" />
        )}

        {/* Spotlight button on hover */}
        {onFocus && (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onFocus(camera);
            }}
            className="absolute top-2.5 right-2.5 p-1.5 bg-black/65 hover:bg-black/85 text-white border border-white/15 rounded-[6px] opacity-0 group-hover:opacity-100 transition-opacity cursor-pointer z-20"
            title="Expand camera"
            aria-label={`Expand ${camera.camera_name}`}
          >
            <Maximize2 className="w-3.5 h-3.5" />
          </button>
        )}
      </div>

      {/* Card Metadata Footer */}
      <div className="p-4 bg-white border-t border-[#E4E7EC] flex flex-col gap-3 flex-1 justify-between">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <h4 className="text-[14px] font-semibold text-[#101828] truncate">
              {camera.camera_name}
            </h4>
            <div className="text-[12px] text-[#667085] truncate mt-0.5">
              <span className="font-mono">{camera.camera_id}</span> ·{' '}
              <span>{camera.zone_id || camera.location_name}</span>
            </div>
          </div>

          <div className="flex items-center gap-1.5 shrink-0">
            {deviceStatusBadge}
            {hasActions && (
              <div className="relative" ref={menuRef}>
                <button
                  type="button"
                  aria-label={`Camera actions for ${camera.camera_name}`}
                  aria-expanded={menuOpen}
                  onClick={(e) => {
                    e.stopPropagation();
                    setMenuOpen((v) => !v);
                  }}
                  className="h-7 w-7 inline-flex items-center justify-center rounded-[6px] border border-[#E4E7EC] bg-white hover:bg-[#F7F9FC] text-[#475467] cursor-pointer"
                >
                  <MoreVertical className="w-3.5 h-3.5" />
                </button>

                {menuOpen && (
                  <div
                    onClick={(e) => e.stopPropagation()}
                    className="absolute right-0 bottom-full mb-1.5 w-44 bg-white border border-[#E4E7EC] rounded-[8px] shadow-lg py-1 z-30"
                  >
                    {onQuarantine && camera.stream_status !== 'quarantined' && (
                      <button
                        type="button"
                        onClick={() => {
                          setMenuOpen(false);
                          onQuarantine(camera);
                        }}
                        className="w-full px-3 py-2 text-left text-[12px] font-medium text-[#B42318] hover:bg-[#FEF3F2] flex items-center gap-2 cursor-pointer"
                      >
                        <ShieldOff className="w-3.5 h-3.5" />
                        Quarantine camera
                      </button>
                    )}
                    {onRelease && camera.stream_status === 'quarantined' && (
                      <button
                        type="button"
                        onClick={() => {
                          setMenuOpen(false);
                          onRelease(camera);
                        }}
                        className="w-full px-3 py-2 text-left text-[12px] font-medium text-[#067647] hover:bg-[#ECFDF3] flex items-center gap-2 cursor-pointer"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        Release quarantine
                      </button>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>

        <div className="pt-2.5 border-t border-[#E4E7EC] flex items-center justify-between text-[12px] text-[#667085] sa-tabular">
          <span>
            {camera.fps !== null ? `${camera.fps.toFixed(1)} FPS` : 'FPS unavailable'}
            {camera.resolution_width && camera.resolution_height
              ? ` · ${camera.resolution_width}×${camera.resolution_height}`
              : ''}
          </span>
          <span>Last seen: {formattedLastComm}</span>
        </div>
      </div>
    </div>
  );
};
