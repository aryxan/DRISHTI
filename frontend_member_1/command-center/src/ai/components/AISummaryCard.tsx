import React from 'react';
import { Sparkles, CheckSquare, AlertOctagon, BookOpen } from 'lucide-react';
import { useIntelligence } from '../context/IntelligenceContext';
import { SkeletonBlock } from './ui/CommandPrimitives';

export const AISummaryCard: React.FC = () => {
  const { selectedIncident, aiSummaryByIncident, openCitation, isDetailLoading } = useIntelligence();

  if (!selectedIncident) return null;

  const summary = aiSummaryByIncident[selectedIncident.incident_id];

  if (isDetailLoading && !summary) {
    return (
      <div className="bg-white border border-[#E4E7EC] rounded-[12px] p-5 space-y-4">
        <SkeletonBlock className="h-5 w-1/3" />
        <SkeletonBlock className="h-20 w-full" />
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <SkeletonBlock className="h-28 w-full" />
          <SkeletonBlock className="h-28 w-full" />
        </div>
      </div>
    );
  }

  if (!summary) {
    return (
      <div className="bg-white border border-[#E4E7EC] rounded-[12px] p-8 text-center text-[#465E73] text-[13px]">
        No AI Summary available for incident {selectedIncident.incident_id}.
      </div>
    );
  }

  return (
    <div className="bg-white border border-[#E4E7EC] rounded-[12px] p-5 sm:p-6 flex flex-col gap-5 text-[#172C41]">
      {/* Header Badge */}
      <div className="flex items-center justify-between border-b border-[#E4E7EC] pb-3.5 gap-3 flex-wrap">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-[8px] bg-[#175999] text-white">
            <Sparkles className="h-4.5 w-4.5 text-white" />
          </div>
          <div>
            <h3 className="text-[16px] font-semibold text-[#101828]">
              EXECUTIVE AI INTELLIGENCE SUMMARY
            </h3>
            <p className="text-[12px] text-[#465E73] mt-0.5 sa-tabular">
              Generated: {new Date(summary.generated_at).toLocaleString()}
            </p>
          </div>
        </div>
      </div>

      {/* Main Narrative Text */}
      <div className="bg-[#F8FAFC] border border-[#D9E2EC] rounded-[8px] p-4 text-[14px] text-[#172C41] leading-relaxed">
        {summary.summary_text}
      </div>

      {/* Grid: Key Findings & Recommended Actions */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {/* Key Findings */}
        <div className="bg-[#F8FAFC] border border-[#D9E2EC] rounded-[8px] p-4">
          <div className="flex items-center gap-2 text-[13px] font-semibold text-[#175999] mb-2.5">
            <CheckSquare className="h-4 w-4 text-[#175999]" />
            <span>KEY FINDINGS</span>
          </div>
          <ul className="space-y-2 text-[13px] text-[#172C41] leading-relaxed">
            {summary.key_findings.map((finding, idx) => (
              <li key={idx} className="flex items-start gap-2">
                <span className="text-[#175999] font-bold">•</span>
                <span>{finding}</span>
              </li>
            ))}
          </ul>
        </div>

        {/* Recommended Actions */}
        <div className="bg-[#F8FAFC] border border-[#D9E2EC] rounded-[8px] p-4">
          <div className="flex items-center gap-2 text-[13px] font-semibold text-[#B54708] mb-2.5">
            <AlertOctagon className="h-4 w-4 text-[#B54708]" />
            <span>RECOMMENDED OPERATIONAL RESPONSE</span>
          </div>
          <ul className="space-y-2 text-[13px] text-[#172C41] leading-relaxed">
            {summary.recommended_actions.map((action, idx) => (
              <li key={idx} className="flex items-start gap-2">
                <span className="text-[#B54708] font-bold">▶</span>
                <span>{action}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>

      {/* Citations Footer */}
      {summary.citations && summary.citations.length > 0 && (
        <div className="pt-3.5 border-t border-[#E4E7EC] flex items-center gap-2 flex-wrap text-xs">
          <div className="flex items-center gap-1.5 text-[12px] font-semibold text-[#465E73] mr-1">
            <BookOpen className="h-3.5 w-3.5 text-[#175999]" />
            <span>SUPPORTING CITATIONS ({summary.citations.length}):</span>
          </div>
          {summary.citations.map((cit) => (
            <button
              key={cit.citation_id}
              type="button"
              onClick={() => openCitation(cit)}
              className="px-2.5 py-1.5 rounded-[6px] bg-[#F3F6FA] hover:bg-[#EAF2FA] border border-[#D9E2EC] hover:border-[#175999] text-[12px] text-[#172C41] hover:text-[#175999] font-medium transition flex items-center gap-1.5 cursor-pointer"
            >
              <span className="font-mono text-[#175999]">[{cit.source_type.toUpperCase()}]</span>
              <span className="truncate max-w-[200px]">{cit.title}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
};
