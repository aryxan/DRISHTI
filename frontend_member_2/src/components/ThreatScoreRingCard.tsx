import React from 'react';
import { useIntelligence } from '../context/IntelligenceContext';

/**
 * Computes a smooth HSL threat color from green (0/100) through amber (50/100) to red (100/100).
 */
function getThreatRingColor(score: number): string {
  const clamped = Math.max(0, Math.min(100, score));
  const hue =
    clamped <= 50
      ? 140 - (clamped / 50) * (140 - 42)
      : 42 - ((clamped - 50) / 50) * 42;
  const saturation = clamped <= 50 ? 74 : 88;
  const lightness = clamped <= 50 ? 44 : 49;
  return `hsl(${Math.round(hue)}, ${saturation}%, ${lightness}%)`;
}

function getThreatLevelLabel(score: number): { label: string; badgeClass: string } {
  if (score >= 80) {
    return { label: 'CRITICAL', badgeClass: 'bg-rose-50 text-rose-700 border-rose-200' };
  }
  if (score >= 60) {
    return { label: 'HIGH', badgeClass: 'bg-amber-50 text-amber-700 border-amber-200' };
  }
  if (score >= 40) {
    return { label: 'ELEVATED', badgeClass: 'bg-blue-50 text-blue-700 border-blue-200' };
  }
  return { label: 'LOW', badgeClass: 'bg-emerald-50 text-emerald-700 border-emerald-200' };
}

export const ThreatScoreRingCard: React.FC = () => {
  const { selectedIncident } = useIntelligence();

  if (!selectedIncident) return null;

  const score = Math.max(0, Math.min(100, selectedIncident.threat_score));
  const ringColor = getThreatRingColor(score);
  const level = getThreatLevelLabel(score);

  const size = 168;
  const center = size / 2;
  const radius = 62;
  const strokeWidth = 14;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference * (1 - score / 100);

  return (
    <div className="bg-white border border-slate-200 rounded-2xl p-4 flex flex-col gap-3 shadow-2xs text-slate-900">
      {/* Simple THREAT SCORE Header */}
      <div className="flex items-center justify-between border-b border-slate-200 pb-2.5">
        <h3 className="text-[11px] font-mono font-bold uppercase tracking-wider text-slate-900">
          THREAT SCORE
        </h3>
        <span className={`px-2 py-0.5 rounded-md text-[10px] font-mono font-bold border ${level.badgeClass}`}>
          {level.label}
        </span>
      </div>

      {/* Ring Chart Container */}
      <div className="flex flex-col items-center justify-center py-2">
        <div className="relative flex items-center justify-center p-3 rounded-full bg-gradient-to-br from-slate-200/70 via-slate-100/80 to-slate-200/60 shadow-inner border border-slate-200/80">
          <svg
            width={size}
            height={size}
            viewBox={`0 0 ${size} ${size}`}
            className="overflow-visible"
            role="img"
            aria-label={`Threat score ${score} out of 100`}
          >
            <defs>
              <filter id="glass-ring-shadow" x="-15%" y="-15%" width="130%" height="130%">
                <feDropShadow dx="0" dy="1" stdDeviation="2" floodColor="#0f172a" floodOpacity="0.12" />
              </filter>
            </defs>

            {/* Outer subtle glass border ring */}
            <circle
              cx={center}
              cy={center}
              r={radius}
              fill="none"
              stroke="rgba(148, 163, 184, 0.35)"
              strokeWidth={strokeWidth + 2}
            />

            {/* Unfilled Half / Background Track: Glassy White Ring */}
            <circle
              cx={center}
              cy={center}
              r={radius}
              fill="none"
              stroke="rgba(255, 255, 255, 0.88)"
              strokeWidth={strokeWidth}
              filter="url(#glass-ring-shadow)"
            />

            {/* Colored Threat Percentage Arc — Starts at top and sweeps counter-clockwise (left half first) */}
            {score > 0 && (
              <circle
                cx={center}
                cy={center}
                r={radius}
                fill="none"
                stroke={ringColor}
                strokeWidth={strokeWidth}
                strokeDasharray={circumference}
                strokeDashoffset={dashOffset}
                strokeLinecap="butt"
                transform={`translate(${size}, 0) scale(-1, 1) rotate(-90 ${center} ${center})`}
                className="transition-all duration-500 ease-out"
              />
            )}
          </svg>

          {/* Center Score Readout inside glassy inner disc */}
          <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
            <div className="w-[98px] h-[98px] rounded-full bg-white/85 backdrop-blur-md border border-white shadow-sm flex items-center justify-center">
              <div className="flex items-baseline gap-0.5 leading-none">
                <span
                  className="text-3xl font-extrabold tracking-tight tabular-nums"
                  style={{ color: ringColor }}
                >
                  {score}
                </span>
                <span className="text-[11px] font-semibold text-slate-400">/100</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
