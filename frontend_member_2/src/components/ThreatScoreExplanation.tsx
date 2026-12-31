import React from 'react';
import { TrendingUp } from 'lucide-react';
import { useIntelligence } from '../context/IntelligenceContext';

export const ThreatScoreExplanation: React.FC = () => {
  const { selectedIncident, aiSummaryByIncident } = useIntelligence();

  if (!selectedIncident) return null;

  const summary = aiSummaryByIncident[selectedIncident.incident_id];
  const explanation = summary?.threat_score_explanation;

  if (!explanation) return <p>Threat analysis unavailable for this incident.</p>;

  const getDefconLabel = (score: number) => {
    if (score >= 80) return { label: 'DEFCON 1 — CRITICAL BREACH', color: 'text-[#B42318] border-[#FECDCA] bg-[#FEF3F2]' };
    if (score >= 60) return { label: 'DEFCON 2 — HIGH ALERT', color: 'text-[#C4320A] border-[#F9DBAF] bg-[#FFF6ED]' };
    if (score >= 40) return { label: 'DEFCON 3 — ELEVATED RISK', color: 'text-[#175CD3] border-[#B2DDFF] bg-[#EFF6FF]' };
    return { label: 'DEFCON 4 — NORMAL POSTURE', color: 'text-[#067647] border-[#ABEFC6] bg-[#ECFDF3]' };
  };

  const defcon = getDefconLabel(explanation.overall_score);

  return (
    <div className="flex flex-col gap-5 text-[#172C41]">
      {/* Page Header (Matches Command Center System Health Header) */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h3 className="text-[24px] sm:text-[26px] font-semibold text-[#101828]">
          THREAT SCORE
        </h3>
        <span className={`px-3 py-1.5 rounded-full text-[12px] font-semibold border ${defcon.color}`}>
          {defcon.label}
        </span>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-12 gap-4">
        {/* Score Gauge & Base Info (Matches Command Center KPI Card) */}
        <div className="md:col-span-4 bg-white border border-[#E4E7EC] rounded-[12px] p-5 flex flex-col items-center justify-center text-center">
          <span className="text-[12px] font-medium text-[#475467] uppercase tracking-wider mb-1">
            COMPUTED THREAT INDEX
          </span>
          <div className="text-[40px] font-semibold text-[#B42318] my-1.5 sa-tabular leading-none">
            {explanation.overall_score}
            <span className="text-[14px] text-[#667085] font-normal">/100</span>
          </div>
          <p className="text-[13px] text-[#475467] sa-tabular mt-1">
            Base Prior Score: <strong className="text-[#101828]">{explanation.base_score}</strong>
          </p>
        </div>

        {/* Factors Breakdown Bars */}
        <div className="md:col-span-8 bg-white border border-[#E4E7EC] rounded-[12px] p-5 space-y-3">
          <div className="flex items-center gap-2 text-[14px] font-semibold text-[#101828]">
            <TrendingUp className="h-4 w-4 text-[#B42318]" />
            <span>PRIMARY RISK FACTORS</span>
          </div>

          {explanation.primary_factors.map((factor, idx) => (
            <div key={idx} className="space-y-1.5 bg-[#F8FAFC] border border-[#D9E2EC] rounded-[8px] p-3">
              <div className="flex items-center justify-between text-[13px]">
                <span className="text-[#101828] font-semibold">{factor.factor}</span>
                {factor.weight != null && <span className="font-mono text-[#B42318] font-semibold sa-tabular">+{factor.weight}%</span>}
              </div>
              {factor.weight != null && <div className="w-full bg-[#E4E7EC] rounded-full h-1.5 overflow-hidden">
                <div
                  className="bg-[#175999] h-full rounded-full transition-all duration-500"
                  style={{ width: `${Math.min(factor.weight * 3, 100)}%` }}
                />
              </div>}
              <p className="text-[12px] text-[#475467]">{factor.description}</p>
            </div>
          ))}
        </div>
      </div>

      {/* Mitigating Factors & Risk Assessment */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {explanation.mitigating_factors.length > 0 && (
          <div className="bg-white border border-[#E4E7EC] rounded-[12px] p-5">
            <div className="text-[13px] font-semibold text-[#067647] mb-2.5">
              <span>MITIGATING FACTORS</span>
            </div>
            <ul className="space-y-2 text-[13px] text-[#475467] leading-relaxed">
              {explanation.mitigating_factors.map((m, idx) => (
                <li key={idx} className="flex items-start gap-2">
                  <span className="text-[#067647] font-bold">✓</span>
                  <span>{m}</span>
                </li>
              ))}
            </ul>
          </div>
        )}

        <div className="bg-white border border-[#E4E7EC] rounded-[12px] p-5">
          <span className="text-[13px] text-[#175999] uppercase font-semibold tracking-wide block mb-2.5">
            INTELLIGENCE SYNTHESIS ASSESSMENT
          </span>
          <p className="text-[13px] text-[#475467] leading-relaxed">
            {explanation.risk_assessment}
          </p>
        </div>
      </div>
    </div>
  );
};
