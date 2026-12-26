import React, { useEffect, useState } from 'react';
import type { CameraCardData } from '../types/camera';
import { isRenderableImageUri } from '../services/api';
import { buildWhepUrl } from '../config/mediamtx';
import { useCommandCenter } from '../context/CommandCenterContext';
import { WhepVideoPlayer } from './WhepVideoPlayer';
import { Check, ExternalLink, Radio, Settings2, X } from 'lucide-react';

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
  const { mediamtxConfig, updateMediaMtxConfig } = useCommandCenter();
  const [imgFailed, setImgFailed] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [isConfigOpen, setIsConfigOpen] = useState(false);
  const [draftHost, setDraftHost] = useState(mediamtxConfig.mediamtxHost);
  const [draftPort, setDraftPort] = useState(mediamtxConfig.mediamtxPort);
  const [draftPath, setDraftPath] = useState(mediamtxConfig.streamPath);

  const isWhepCamera = camera.camera_id.toUpperCase() === 'CAM-MOBILE-01';

  useEffect(() => {
    setImgFailed(false);
  }, [camera.thumbnail_url]);

  useEffect(() => {
    if (isWhepCamera) return;
    const timer = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [isWhepCamera]);

  useEffect(() => {
    if (isConfigOpen) {
      setDraftHost(mediamtxConfig.mediamtxHost);
      setDraftPort(mediamtxConfig.mediamtxPort);
      setDraftPath(mediamtxConfig.streamPath);
    }
  }, [isConfigOpen, mediamtxConfig]);

  if (isWhepCamera) {
    const whepUrl = buildWhepUrl(mediamtxConfig);
    const isLive =
      camera.stream_status !== 'offline' && camera.stream_status !== 'quarantined';

    const handleSaveConfig = (e: React.FormEvent) => {
      e.preventDefault();
      e.stopPropagation();
      updateMediaMtxConfig({
        mediamtxHost: draftHost,
        mediamtxPort: draftPort,
        streamPath: draftPath,
      });
      setIsConfigOpen(false);
    };

    return (
      <div className="relative w-full h-full bg-slate-950 overflow-hidden">
        <WhepVideoPlayer
          whepUrl={whepUrl}
          isLive={isLive}
          zoomLevel={zoomLevel}
          cameraName={camera.camera_name}
        />

        {/* Feed header badges + inline MediaMTX config trigger */}
        <div
          onClick={(e) => e.stopPropagation()}
          className="absolute top-2.5 left-2.5 flex flex-wrap items-center gap-1.5 z-20"
        >
          <span className="px-1.5 py-0.5 rounded bg-black/75 border border-white/15 text-[10px] font-mono font-bold text-white">
            {camera.camera_id}
          </span>
          <span className="px-1.5 py-0.5 rounded bg-sky-950/85 border border-sky-400/30 text-[10px] font-mono text-sky-300">
            WHEP • {mediamtxConfig.mediamtxHost}:{mediamtxConfig.mediamtxPort}/{mediamtxConfig.streamPath}
          </span>
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              setIsConfigOpen((v) => !v);
            }}
            title="Edit MediaMTX IP / Port / Stream Path"
            className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-black/75 hover:bg-black/95 border border-white/20 text-[10px] font-mono text-slate-200 hover:text-white cursor-pointer transition-colors"
          >
            <Settings2 className="w-3 h-3" />
            <span>MediaMTX</span>
          </button>
        </div>

        {/* Inline MediaMTX Settings Popover Bar */}
        {isConfigOpen && (
          <form
            onSubmit={handleSaveConfig}
            onClick={(e) => e.stopPropagation()}
            className="absolute top-10 left-2.5 right-2.5 z-30 p-2 rounded-lg bg-slate-950/95 border border-sky-500/40 shadow-xl backdrop-blur-md flex flex-wrap items-center gap-1.5 text-[10px] font-mono"
          >
            <input
              type="text"
              value={draftHost}
              onChange={(e) => setDraftHost(e.target.value)}
              placeholder="Host IP"
              aria-label="MediaMTX Host"
              className="w-28 px-2 py-1 rounded bg-slate-900 border border-slate-700 text-white focus:outline-none focus:border-sky-400"
            />
            <input
              type="text"
              value={draftPort}
              onChange={(e) => setDraftPort(e.target.value)}
              placeholder="8889"
              aria-label="MediaMTX Port"
              className="w-14 px-2 py-1 rounded bg-slate-900 border border-slate-700 text-white focus:outline-none focus:border-sky-400"
            />
            <input
              type="text"
              value={draftPath}
              onChange={(e) => setDraftPath(e.target.value)}
              placeholder="cam-mobile-01"
              aria-label="MediaMTX Stream Path"
              className="w-28 flex-1 min-w-[90px] px-2 py-1 rounded bg-slate-900 border border-slate-700 text-white focus:outline-none focus:border-sky-400"
            />
            <button
              type="submit"
              title="Apply & reconnect WHEP"
              className="inline-flex items-center gap-1 px-2 py-1 rounded bg-sky-600 hover:bg-sky-500 text-white font-semibold cursor-pointer"
            >
              <Check className="w-3 h-3" />
              Save
            </button>
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                setIsConfigOpen(false);
              }}
              title="Cancel"
              className="p-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 cursor-pointer"
            >
              <X className="w-3 h-3" />
            </button>
          </form>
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
            <span className="hidden sm:inline">Open on Phone</span>
          </a>
        )}
      </div>
    );
  }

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
