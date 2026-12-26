import React, { useEffect, useState } from 'react';
import type { CameraCardData } from '../types/camera';
import { isRenderableImageUri } from '../services/api';
import { ExternalLink, Radio } from 'lucide-react';

interface CameraMediaFeedProps {
  camera: CameraCardData;
  zoomLevel?: number;
  popOutOffsetClass?: string;
}

const FRAME_STALE_MS = 2800;

export const CameraMediaFeed: React.FC<CameraMediaFeedProps> = ({
  camera,
  zoomLevel = 1,
  popOutOffsetClass = 'top-2.5 right-2.5',
}) => {
  const [imgFailed, setImgFailed] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    setImgFailed(false);
  }, [camera.thumbnail_url]);

  useEffect(() => {
    const timer = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  const frameTimestamp = camera.last_frame_at ?? camera.latest_event_time;
  const frameAgeMs = frameTimestamp
    ? Math.max(0, nowMs - new Date(frameTimestamp).getTime())
    : null;
  const isFresh =
    camera.stream_status !== 'offline' &&
    camera.stream_status !== 'quarantined' &&
    frameAgeMs !== null &&
    frameAgeMs <= FRAME_STALE_MS;
  const hasFrameImage = !imgFailed && isFresh && isRenderableImageUri(camera.thumbnail_url);

  if (hasFrameImage) {
    const ageSeconds = frameAgeMs !== null ? Math.round(frameAgeMs / 1000) : 0;

    return (
      <div className="relative w-full h-full bg-slate-950 overflow-hidden">
        <img
          src={camera.thumbnail_url}
          alt={camera.camera_name}
          onError={() => setImgFailed(true)}
          style={zoomLevel !== 1 ? { transform: `scale(${zoomLevel})` } : undefined}
          className="w-full h-full object-cover transition-transform duration-300 origin-center"
        />
        <div className="absolute inset-0 bg-gradient-to-t from-black/75 via-transparent to-black/25 pointer-events-none" />

        {/* Telecast forensic metadata overlay badges */}
        <div className="absolute top-2.5 left-2.5 flex flex-wrap items-center gap-1.5 z-10 pointer-events-none">
          <span className="px-1.5 py-0.5 rounded bg-black/75 border border-white/15 text-[10px] font-mono font-bold text-white">
            {camera.camera_id}
          </span>
          <span className="px-1.5 py-0.5 rounded bg-black/75 border border-white/15 text-[10px] font-mono text-emerald-300">
            {camera.fps !== null ? `${camera.fps.toFixed(1)} FPS • ` : ''}
            {ageSeconds}s ago
          </span>
          {camera.latest_evidence_sha256 && (
            <span
              title={`SHA-256: ${camera.latest_evidence_sha256}`}
              className="px-1.5 py-0.5 rounded bg-emerald-950/85 border border-emerald-400/30 text-[10px] font-mono text-emerald-300"
            >
              sha256:{camera.latest_evidence_sha256.slice(0, 10)}…
            </span>
          )}
        </div>

        {camera.edge_node_url && (
          <a
            href={camera.edge_node_url}
            target="_blank"
            rel="noopener noreferrer"
            onClick={(e) => e.stopPropagation()}
            title="Open Edge Camera Node on Phone"
            className={`absolute ${popOutOffsetClass} inline-flex items-center gap-1 px-2 py-1 rounded-md bg-black/65 hover:bg-black/85 text-white border border-white/15 text-[10px] font-mono transition-colors z-20`}
          >
            <ExternalLink className="w-3 h-3" />
            <span className="hidden sm:inline">Open on Phone</span>
          </a>
        )}
      </div>
    );
  }

  return (
    <div className="relative w-full h-full flex flex-col items-center justify-center bg-slate-950 text-slate-400 gap-2 px-4 text-center">
      <Radio className="w-7 h-7 text-blue-400/80" />
      <div className="text-xs font-mono font-semibold text-slate-200">
        {camera.stream_status === 'offline' || camera.frame_error === 'STREAM STOPPED'
          ? 'STREAM STOPPED'
          : 'NO SIGNAL'}
      </div>
      <div className="text-[11px] font-mono text-slate-400 max-w-xs">
        {camera.camera_name} • {camera.zone_id || camera.location_name}
      </div>
      {camera.frame_error && (
        <div className="text-[10px] font-mono text-slate-500">{camera.frame_error}</div>
      )}
      {camera.edge_node_url && (
        <a
          href={camera.edge_node_url}
          target="_blank"
          rel="noopener noreferrer"
          onClick={(e) => e.stopPropagation()}
          title="Open Edge Camera Node on Phone"
          className={`absolute ${popOutOffsetClass} inline-flex items-center gap-1 px-2 py-1 rounded-md bg-black/65 hover:bg-black/85 text-white border border-white/15 text-[10px] font-mono transition-colors z-20`}
        >
          <ExternalLink className="w-3 h-3" />
          <span>Open on Phone</span>
        </a>
      )}
    </div>
  );
};
