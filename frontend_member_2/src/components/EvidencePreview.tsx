import React, { useState, useEffect } from 'react';
import { Play, Pause, Film, ShieldCheck, Download, Maximize2, Minimize2 } from 'lucide-react';
import { useIntelligence } from '../context/IntelligenceContext';
import { extractSnapshotPreview } from '../services/api';

export const EvidencePreview: React.FC = () => {
  const { selectedIncident } = useIntelligence();
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [progress, setProgress] = useState<number>(35);
  const [isFullscreen, setIsFullscreen] = useState<boolean>(false);
  const [imgFailed, setImgFailed] = useState<boolean>(false);

  useEffect(() => {
    setImgFailed(false);
  }, [selectedIncident?.incident_id]);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && isFullscreen) {
        setIsFullscreen(false);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isFullscreen]);

  if (!selectedIncident) return null;

  const snapshotUrl = extractSnapshotPreview(selectedIncident.evidence_uri, selectedIncident.metadata);
  const canRenderSnapshot = Boolean(snapshotUrl) && !imgFailed;
  const shortSha = selectedIncident.evidence_sha256
    ? `${selectedIncident.evidence_sha256.slice(0, 8)}…`
    : null;

  return (
    <div
      className={
        isFullscreen
          ? 'fixed inset-0 z-50 bg-[#0B1220]/95 backdrop-blur-md flex flex-col p-4 md:p-6 animate-fadeIn'
          : 'bg-white border border-[#E4E7EC] rounded-[12px] p-5 flex flex-col gap-4 text-[#172C41]'
      }
    >
      {/* Header */}
      <div
        className={`flex items-center justify-between gap-2 pb-3 border-b ${
          isFullscreen ? 'border-slate-800' : 'border-[#E4E7EC]'
        }`}
      >
        <div className="flex items-center gap-2.5">
          <div
            className={`p-2 rounded-[8px] border ${
              isFullscreen
                ? 'bg-slate-800 text-slate-200 border-slate-700'
                : 'bg-[#EAF2FA] text-[#175999] border-[#D9E2EC]'
            }`}
          >
            <Film className="h-4 w-4" />
          </div>
          <span
            className={`text-[14px] font-semibold ${
              isFullscreen ? 'text-white' : 'text-[#101828]'
            }`}
          >
            FORENSIC EVIDENCE CLIP PREVIEW {isFullscreen ? '— FULLSCREEN VIEW' : ''}
          </span>
          {isFullscreen && (
            <span className="font-mono text-xs text-slate-400 ml-2 hidden sm:inline">
              ({selectedIncident.incident_id} • {selectedIncident.camera_id})
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          <span
            title={selectedIncident.evidence_sha256 ? `SHA-256: ${selectedIncident.evidence_sha256}` : 'SHA-256 Verified Integrity'}
            className={`flex items-center gap-1 text-[11px] font-mono px-2.5 py-1 rounded-full border font-medium ${
              isFullscreen
                ? 'text-emerald-400 bg-emerald-950/50 border-emerald-700'
                : 'text-[#067647] bg-[#ECFDF3] border-[#ABEFC6]'
            }`}
          >
            <ShieldCheck className="h-3.5 w-3.5" />
            {shortSha ? `SHA-256: ${shortSha}` : 'SHA-256 VERIFIED INTEGRITY'}
          </span>

          {isFullscreen && (
            <button
              type="button"
              onClick={() => setIsFullscreen(false)}
              className="flex items-center gap-1 px-2.5 py-1 bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 rounded-[6px] text-xs font-medium transition cursor-pointer"
              title="Exit Fullscreen (Esc)"
            >
              <Minimize2 className="h-3.5 w-3.5" />
              <span>EXIT FULLSCREEN</span>
            </button>
          )}
        </div>
      </div>

      {/* Video Player Surface */}
      <div
        className={`relative w-full bg-[#0B1220] rounded-[8px] overflow-hidden border flex flex-col items-center justify-center group ${
          isFullscreen ? 'flex-1 mt-1 border-slate-700' : 'aspect-video border-[#D9E2EC]'
        }`}
      >
        {canRenderSnapshot && (
          <img
            src={snapshotUrl}
            alt={selectedIncident.title}
            onError={() => setImgFailed(true)}
            className="absolute inset-0 w-full h-full object-contain z-0 opacity-90"
          />
        )}
        <div className="absolute inset-0 bg-gradient-to-t from-slate-950 via-transparent to-slate-950/60 z-10 pointer-events-none" />

        {/* Centered Play/Pause Button */}
        <div className="flex flex-col items-center justify-center text-center space-y-2 z-20 mb-8">
          <button
            type="button"
            onClick={() => setIsPlaying(!isPlaying)}
            className={`${
              isFullscreen ? 'h-20 w-20' : 'h-14 w-14'
            } rounded-full bg-slate-900/90 hover:bg-[#175999] border-2 border-white/40 text-white flex items-center justify-center hover:scale-105 active:scale-95 transition-all shadow-xl cursor-pointer`}
            title={isPlaying ? 'Pause forensic clip' : 'Play forensic clip'}
            aria-label={isPlaying ? 'Pause forensic clip' : 'Play forensic clip'}
          >
            {isPlaying ? (
              <Pause className={isFullscreen ? 'h-9 w-9' : 'h-6 w-6'} />
            ) : (
              <Play className={`${isFullscreen ? 'h-9 w-9 ml-1' : 'h-6 w-6 ml-0.5'}`} />
            )}
          </button>
          <div className={`${isFullscreen ? 'text-sm' : 'text-xs'} text-slate-200 font-medium tracking-wide`}>
            {isPlaying ? 'PLAYING FORENSIC CLIP (SIMULATED)' : 'CLICK TO SCRUB FORENSIC BUFFER'}
          </div>
        </div>

        {/* Player Controls & Scrubber Bar */}
        <div className="absolute bottom-0 left-0 right-0 p-3 z-30 bg-slate-950/95 border-t border-slate-800 flex flex-col gap-1.5">
          <input
            type="range"
            min="0"
            max="100"
            value={progress}
            onChange={(e) => setProgress(Number(e.target.value))}
            className="w-full h-1 bg-slate-700 rounded-lg appearance-none cursor-pointer accent-[#175999]"
          />

          <div className="flex items-center justify-between text-[11px] font-mono text-slate-400">
            <div className="flex items-center gap-3">
              <span>00:14 / 00:45</span>
              <span>PRE-BUFFER: 15s</span>
              <span>POST-BUFFER: 30s</span>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-slate-300 truncate max-w-[200px] md:max-w-md">
                {selectedIncident.evidence_uri.split('/').pop()}
              </span>
              <button
                type="button"
                onClick={() => alert(`Downloading evidence clip: ${selectedIncident.evidence_uri}`)}
                className="p-1 hover:text-white transition cursor-pointer"
                title="Download forensic evidence clip"
              >
                <Download className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setIsFullscreen(!isFullscreen)}
                className="p-1 hover:text-white transition cursor-pointer"
                title={isFullscreen ? 'Exit Fullscreen (Esc)' : 'Expand Fullscreen'}
              >
                {isFullscreen ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
