import React, { useEffect, useState } from 'react';
import type { CameraCardData } from '../types/camera';
import { isRenderableImageUri } from '../services/api';
import { ExternalLink, Radio, ShieldAlert } from 'lucide-react';

interface CameraMediaFeedProps {
  camera: CameraCardData;
  zoomLevel?: number;
  popOutOffsetClass?: string;
}

export const CameraMediaFeed: React.FC<CameraMediaFeedProps> = ({
  camera,
  zoomLevel = 1,
  popOutOffsetClass = 'top-2.5 right-2.5',
}) => {
  const [imgFailed, setImgFailed] = useState(false);
  const [iframeBlocked, setIframeBlocked] = useState(false);

  useEffect(() => {
    setImgFailed(false);
  }, [camera.thumbnail_url]);

  const hasFrameImage = !imgFailed && isRenderableImageUri(camera.thumbnail_url);

  if (hasFrameImage) {
    const formattedTime = camera.latest_event_time
      ? new Date(camera.latest_event_time).toLocaleTimeString('en-US', {
          hour: '2-digit',
          minute: '2-digit',
          second: '2-digit',
          hour12: false,
        })
      : null;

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

        {/* Frame forensic metadata overlay badges */}
        <div className="absolute top-2.5 left-2.5 flex flex-wrap items-center gap-1.5 z-10 pointer-events-none">
          {camera.latest_event_id && (
            <span className="px-1.5 py-0.5 rounded bg-black/75 border border-white/15 text-[10px] font-mono text-white">
              {camera.latest_event_id}
            </span>
          )}
          {formattedTime && (
            <span className="px-1.5 py-0.5 rounded bg-black/75 border border-white/15 text-[10px] font-mono text-slate-200">
              {formattedTime}
            </span>
          )}
          {camera.latest_evidence_sha256 && (
            <span
              title={`SHA-256: ${camera.latest_evidence_sha256}`}
              className="px-1.5 py-0.5 rounded bg-emerald-950/85 border border-emerald-400/30 text-[10px] font-mono text-emerald-300"
            >
              sha256:{camera.latest_evidence_sha256.slice(0, 10)}…
            </span>
          )}
        </div>
      </div>
    );
  }

  if (camera.edge_node_url && !iframeBlocked) {
    return (
      <div className="relative w-full h-full bg-slate-950 overflow-hidden">
        <iframe
          src={camera.edge_node_url}
          title={camera.camera_name}
          allow="camera; microphone; autoplay"
          onError={() => setIframeBlocked(true)}
          className="w-full h-full border-0 bg-slate-950"
        />

        {/* Small corner pop-out icon + framing fallback toggle */}
        <div
          className={`absolute ${popOutOffsetClass} flex items-center gap-1 z-20`}
          onClick={(e) => e.stopPropagation()}
        >
          <button
            type="button"
            onClick={() => setIframeBlocked(true)}
            title="If the Edge Node blocks iframe embedding, click to show fallback"
            className="px-1.5 py-1 rounded-md bg-black/65 hover:bg-black/85 text-slate-300 hover:text-white border border-white/15 text-[9px] font-mono cursor-pointer transition-colors"
          >
            Blocked?
          </button>
          <a
            href={camera.edge_node_url}
            target="_blank"
            rel="noopener noreferrer"
            title="Pop out Edge Node in new tab"
            className="p-1.5 rounded-md bg-black/65 hover:bg-black/85 text-white border border-white/15 transition-colors"
          >
            <ExternalLink className="w-3.5 h-3.5" />
          </a>
        </div>
      </div>
    );
  }

  return (
    <div className="w-full h-full flex flex-col items-center justify-center bg-slate-950 text-slate-400 gap-2 px-4 text-center">
      {iframeBlocked ? (
        <ShieldAlert className="w-7 h-7 text-amber-400" />
      ) : (
        <Radio className="w-7 h-7 text-blue-400/80" />
      )}
      <div className="text-xs font-mono font-semibold text-slate-200">
        {iframeBlocked ? 'EDGE NODE FRAMING BLOCKED' : 'NO LIVE SIGNAL'}
      </div>
      <div className="text-[11px] font-mono text-slate-400 max-w-xs">
        {iframeBlocked
          ? 'The Edge Node host refused inline iframe embedding. Use the pop-out link to open it directly.'
          : `${camera.camera_name} • ${camera.zone_id || camera.location_name}`}
      </div>
      {camera.edge_node_url && (
        <a
          href={camera.edge_node_url}
          target="_blank"
          rel="noopener noreferrer"
          onClick={(e) => e.stopPropagation()}
          className="mt-1 inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-[#1D4ED8] hover:bg-[#1E40AF] text-white text-[11px] font-mono font-semibold transition-colors z-20"
        >
          <ExternalLink className="w-3 h-3" />
          Open Edge Node
        </a>
      )}
    </div>
  );
};
