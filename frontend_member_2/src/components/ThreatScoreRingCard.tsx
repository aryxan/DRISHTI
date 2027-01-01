import React, { useId } from 'react';
import { useIntelligence } from '../context/IntelligenceContext';

/**
 * Computes a smooth HSL threat color from green (0/100) through amber (50/100) to red (100/100).
 */
export function getThreatRingColor(score: number): string {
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
    return { label: 'CRITICAL', badgeClass: 'bg-[#FEF3F2] text-[#B42318] border-[#FECDCA]' };
  }
  if (score >= 60) {
    return { label: 'HIGH', badgeClass: 'bg-[#FFF6ED] text-[#C4320A] border-[#F9DBAF]' };
  }
  if (score >= 40) {
    return { label: 'ELEVATED', badgeClass: 'bg-[#EFF6FF] text-[#175CD3] border-[#B2DDFF]' };
  }
  return { label: 'LOW', badgeClass: 'bg-[#ECFDF3] text-[#067647] border-[#ABEFC6]' };
}

export const ThreatScoreRingGraphic: React.FC<{ score: number }> = ({ score: rawScore }) => {
  const filterId = useId();
  const score = Math.max(0, Math.min(100, rawScore));
  const ringColor = getThreatRingColor(score);

  const size = 168;
  const center = size / 2;
  const radius = 62;
  const strokeWidth = 14;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference * (1 - score / 100);

  return (
    <div className="relative flex items-center justify-center p-3 rounded-full bg-gradient-to-br from-slate-200/70 via-slate-100/80 to-slate-200/60 shadow-inner border border-[#D9E2EC]">
      <svg
        width={size}
        height={size}
        viewBox={`0 0 ${size} ${size}`}
        className="overflow-visible"
        role="img"
        aria-label={`Threat score ${score} out of 100`}
      >
        <defs>
          <filter id={filterId} x="-15%" y="-15%" width="130%" height="130%">
            <feDropShadow dx="0" dy="1" stdDeviation="2" floodColor="#0f172a" floodOpacity="0.12" />
          </filter>
        </defs>

        <circle
          cx={center}
          cy={center}
          r={radius}
          fill="none"
          stroke="rgba(148, 163, 184, 0.35)"
          strokeWidth={strokeWidth + 2}
        />

        <circle
          cx={center}
          cy={center}
          r={radius}
          fill="none"
          stroke="rgba(255, 255, 255, 0.88)"
          strokeWidth={strokeWidth}
          filter={`url(#${filterId})`}
        />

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

      <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
        <div className="w-[98px] h-[98px] rounded-full bg-white/85 backdrop-blur-md border border-white shadow-sm flex items-center justify-center">
          <div className="flex items-baseline gap-0.5 leading-none sa-tabular">
            <span
              className="text-3xl font-bold tracking-tight"
              style={{ color: ringColor }}
            >
              {score}
            </span>
            <span className="text-[11px] font-medium text-[#465E73]">/100</span>
          </div>
        </div>
      </div>
    </div>
  );
};

export const ThreatScoreRingCard: React.FC = () => {
  const { selectedIncident } = useIntelligence();

  if (!selectedIncident) return null;

  const score = Math.max(0, Math.min(100, selectedIncident.threat_score));
  const level = getThreatLevelLabel(score);

  return (
    <div className="bg-white border border-[#E4E7EC] rounded-[12px] p-5 flex flex-col gap-3 text-[#172C41]">
      {/* Simple THREAT SCORE Header */}
      <div className="flex items-center justify-between border-b border-[#E4E7EC] pb-3">
        <h3 className="text-[14px] font-semibold uppercase tracking-wide text-[#101828]">
          THREAT SCORE
        </h3>
        <span className={`px-2 py-0.5 rounded-full text-[11px] font-medium border ${level.badgeClass}`}>
          {level.label}
        </span>
      </div>

      {/* Ring Chart Container */}
      <div className="flex flex-col items-center justify-center py-2">
        <ThreatScoreRingGraphic score={score} />
      </div>
    </div>
  );
};
