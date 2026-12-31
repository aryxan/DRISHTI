import React, { useState, useEffect, useRef } from 'react';
import { Target, Eye, EyeOff, Navigation, Layers } from 'lucide-react';
import type { TrackTrajectory } from '../types/track';
import { useIntelligence } from '../context/IntelligenceContext';

export const TrackTrajectoryOverlay: React.FC = () => {
  const { selectedIncident, tracksByIncident } = useIntelligence();
  const [showBoxes, setShowBoxes] = useState<boolean>(true);
  const [showTrajectories, setShowTrajectories] = useState<boolean>(true);
  const [showPoints, setShowPoints] = useState<boolean>(true);
  const [selectedTrackId, setSelectedTrackId] = useState<string | null>(null);

  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  const tracks: TrackTrajectory[] = selectedIncident
    ? tracksByIncident[selectedIncident.incident_id] || []
    : [];

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const width = canvas.width;
    const height = canvas.height;
    ctx.clearRect(0, 0, width, height);

    tracks.forEach((track) => {
      const isFocused = !selectedTrackId || selectedTrackId === track.track_id;
      const alpha = isFocused ? 1.0 : 0.25;

      if (showTrajectories && track.trajectory_points.length > 1) {
        ctx.beginPath();
        ctx.strokeStyle = track.color;
        ctx.lineWidth = isFocused ? 3 : 1.5;
        ctx.globalAlpha = alpha;
        ctx.setLineDash([6, 4]);

        track.trajectory_points.forEach((pt, idx) => {
          const px = (pt.x / 100) * width;
          const py = (pt.y / 100) * height;
          if (idx === 0) ctx.moveTo(px, py);
          else ctx.lineTo(px, py);
        });
        ctx.stroke();
        ctx.setLineDash([]);
      }

      if (showPoints) {
        track.trajectory_points.forEach((pt) => {
          const px = (pt.x / 100) * width;
          const py = (pt.y / 100) * height;

          ctx.beginPath();
          ctx.arc(px, py, isFocused ? 4 : 2, 0, 2 * Math.PI);
          ctx.fillStyle = track.color;
          ctx.globalAlpha = alpha;
          ctx.fill();

          ctx.strokeStyle = '#000';
          ctx.lineWidth = 1;
          ctx.stroke();
        });
      }

      if (showBoxes) {
        const box = track.bounding_box;
        const bx = (box.x / 100) * width;
        const by = (box.y / 100) * height;
        const bw = (box.width / 100) * width;
        const bh = (box.height / 100) * height;

        ctx.strokeStyle = track.color;
        ctx.lineWidth = isFocused ? 2 : 1;
        ctx.globalAlpha = alpha;
        ctx.strokeRect(bx, by, bw, bh);

        const cornerLen = 6;
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(bx, by + cornerLen);
        ctx.lineTo(bx, by);
        ctx.lineTo(bx + cornerLen, by);
        ctx.stroke();

        ctx.fillStyle = 'rgba(11, 18, 32, 0.88)';
        ctx.fillRect(bx, Math.max(by - 18, 0), Math.max(bw, 90), 16);

        ctx.font = 'bold 9px "Inter", sans-serif';
        ctx.fillStyle = track.color;
        ctx.globalAlpha = 1.0;
        ctx.fillText(`${track.track_id} [${track.object_type.toUpperCase()}]`, bx + 4, Math.max(by - 6, 11));
      }
    });
  }, [tracks, showBoxes, showTrajectories, showPoints, selectedTrackId]);

  if (!selectedIncident) return null;

  return (
    <div className="bg-white border border-[#E4E7EC] rounded-[12px] p-5 flex flex-col gap-4 text-[#172C41]">
      <div className="flex items-center justify-between flex-wrap gap-2 pb-3 border-b border-[#E4E7EC]">
        <div className="flex items-center gap-2.5">
          <div className="p-2 rounded-[8px] bg-[#EAF2FA] text-[#175999] border border-[#D9E2EC]">
            <Target className="h-4 w-4" />
          </div>
          <span className="text-[14px] font-semibold text-[#101828]">
            TRACK TRAJECTORY OVERLAY &amp; SPATIAL PATTERNS ({tracks.length} TARGETS)
          </span>
        </div>

        <div className="flex items-center gap-1.5 text-[11px] font-medium">
          <button
            type="button"
            onClick={() => setShowBoxes(!showBoxes)}
            className={`flex items-center gap-1 px-2.5 py-1 rounded-[6px] border transition cursor-pointer ${
              showBoxes
                ? 'bg-[#175999] border-[#175999] text-white'
                : 'bg-[#F8FAFC] border-[#D9E2EC] text-[#465E73] hover:bg-[#E8EFF7]'
            }`}
          >
            {showBoxes ? <Eye className="h-3 w-3" /> : <EyeOff className="h-3 w-3" />}
            <span>BOUNDING BOXES</span>
          </button>

          <button
            type="button"
            onClick={() => setShowTrajectories(!showTrajectories)}
            className={`flex items-center gap-1 px-2.5 py-1 rounded-[6px] border transition cursor-pointer ${
              showTrajectories
                ? 'bg-[#175999] border-[#175999] text-white'
                : 'bg-[#F8FAFC] border-[#D9E2EC] text-[#465E73] hover:bg-[#E8EFF7]'
            }`}
          >
            <Navigation className="h-3 w-3" />
            <span>TRAJECTORIES</span>
          </button>

          <button
            type="button"
            onClick={() => setShowPoints(!showPoints)}
            className={`flex items-center gap-1 px-2.5 py-1 rounded-[6px] border transition cursor-pointer ${
              showPoints
                ? 'bg-[#175999] border-[#175999] text-white'
                : 'bg-[#F8FAFC] border-[#D9E2EC] text-[#465E73] hover:bg-[#E8EFF7]'
            }`}
          >
            <Layers className="h-3 w-3" />
            <span>KEYFRAMES</span>
          </button>
        </div>
      </div>

      <div className="relative aspect-video w-full bg-[#0B1220] rounded-[8px] overflow-hidden border border-[#D9E2EC]">
        <div className="absolute inset-0 bg-[radial-gradient(#1e293b_1px,transparent_1px)] [background-size:16px_16px] opacity-40" />
        <div className="absolute top-2.5 left-2.5 font-mono text-[11px] text-white bg-black/75 px-2.5 py-1 rounded-[6px] border border-white/15 z-20">
          CAM: {selectedIncident.camera_id} • 1920x1080 • 30 FPS
        </div>

        <canvas
          ref={canvasRef}
          width={640}
          height={360}
          className="w-full h-full relative z-10"
        />
      </div>

      {tracks.length > 0 && (
        <div className="flex items-center gap-2 pt-3 border-t border-[#E4E7EC] flex-wrap">
          <span className="text-[11px] font-semibold text-[#465E73] uppercase">SELECT TRACK:</span>
          <button
            type="button"
            onClick={() => setSelectedTrackId(null)}
            className={`px-2.5 py-1 rounded-[6px] text-[11px] font-mono font-medium transition border cursor-pointer ${
              !selectedTrackId
                ? 'bg-[#175999] border-[#175999] text-white'
                : 'bg-[#F8FAFC] border-[#D9E2EC] text-[#465E73] hover:bg-[#E8EFF7]'
            }`}
          >
            ALL TARGETS
          </button>
          {tracks.map((t) => (
            <button
              type="button"
              key={t.track_id}
              onClick={() => setSelectedTrackId(t.track_id)}
              className={`px-2.5 py-1 rounded-[6px] text-[11px] font-mono font-medium transition border flex items-center gap-1.5 cursor-pointer ${
                selectedTrackId === t.track_id
                  ? 'bg-[#175999] border-[#175999] text-white'
                  : 'bg-[#F8FAFC] border-[#D9E2EC] text-[#465E73] hover:bg-[#E8EFF7]'
              }`}
            >
              <span className="h-2 w-2 rounded-full" style={{ backgroundColor: t.color }} />
              <span>{t.track_id}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
};
