import React from 'react';
import { Sparkles, CheckSquare, AlertOctagon, BookOpen } from 'lucide-react';
import { useIntelligence } from '../context/IntelligenceContext';

export const AISummaryCard: React.FC = () => {
  const { selectedIncident, aiSummaryByIncident, openCitation, isDetailLoading } = useIntelligence();

  if (!selectedIncident) return null;

  const summary = aiSummaryByIncident[selectedIncident.incident_id];

  if (isDetailLoading && !summary) {
    return (
      <div className="bg-white border border-slate-300 rounded-xl p-4 animate-pulse shadow-2xs">
        <div className="h-4 bg-slate-200 rounded w-1/3 mb-4" />
        <div className="h-16 bg-slate-100 rounded mb-4" />
        <div className="h-20 bg-slate-100 rounded" />
      </div>
    );
  }

  if (!summary) {
    return (
      <div className="bg-white border border-slate-300 rounded-xl p-6 text-center text-slate-500 font-mono text-xs shadow-2xs">
        No AI Summary available for incident {selectedIncident.incident_id}.
      </div>
    );
  }

  return (
    <div className="bg-white border border-slate-200 rounded-2xl p-6 flex flex-col gap-5 shadow-2xs text-slate-900">
      {/* Header Badge */}
      <div className="flex items-center justify-between border-b border-slate-200 pb-3.5 gap-3 flex-wrap">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-xl bg-blue-600 text-white shadow-xs">
            <Sparkles className="h-4.5 w-4.5 text-white" />
          </div>
          <div>
            <h3 className="text-[13px] font-mono font-bold uppercase tracking-wider text-slate-900">
              EXECUTIVE AI INTELLIGENCE SUMMARY
            </h3>
            <p className="text-[11px] font-mono text-slate-500 mt-0.5">
              Generated: {new Date(summary.generated_at).toLocaleString()}
            </p>
          </div>
        </div>
      </div>

      {/* Main Narrative Text */}
      <div className="bg-slate-50 border border-slate-200 rounded-xl p-4 text-[13px] text-slate-800 leading-relaxed font-sans">
        {summary.summary_text}
      </div>

      {/* Grid: Key Findings & Recommended Actions */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {/* Key Findings */}
        <div className="bg-slate-50/80 border border-slate-200 rounded-xl p-4">
          <div className="flex items-center gap-2 text-xs font-mono font-bold text-slate-700 mb-2.5">
            <CheckSquare className="h-4 w-4 text-slate-500" />
            <span>KEY FINDINGS</span>
          </div>
          <ul className="space-y-2 text-[13px] text-slate-700 font-sans leading-relaxed">
            {summary.key_findings.map((finding, idx) => (
              <li key={idx} className="flex items-start gap-2">
                <span className="text-slate-500 font-bold">•</span>
                <span>{finding}</span>
              </li>
            ))}
          </ul>
        </div>

        {/* Recommended Actions */}
        <div className="bg-slate-50/80 border border-slate-200 rounded-xl p-4">
          <div className="flex items-center gap-2 text-xs font-mono font-bold text-amber-800 mb-2.5">
            <AlertOctagon className="h-4 w-4 text-amber-600" />
            <span>RECOMMENDED OPERATIONAL RESPONSE</span>
          </div>
          <ul className="space-y-2 text-[13px] text-slate-700 font-sans leading-relaxed">
            {summary.recommended_actions.map((action, idx) => (
              <li key={idx} className="flex items-start gap-2">
                <span className="text-amber-600 font-bold">▶</span>
                <span>{action}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>

      {/* Citations Footer */}
      {summary.citations && summary.citations.length > 0 && (
        <div className="pt-3 border-t border-slate-200 flex items-center gap-2 flex-wrap text-xs">
          <div className="flex items-center gap-1.5 text-[11px] font-mono text-slate-500 uppercase font-bold mr-1">
            <BookOpen className="h-3.5 w-3.5 text-slate-500" />
            <span>SUPPORTING CITATIONS ({summary.citations.length}):</span>
          </div>
          {summary.citations.map((cit) => (
            <button
              key={cit.citation_id}
              onClick={() => openCitation(cit)}
              className="px-2.5 py-1.5 rounded-lg bg-slate-50 hover:bg-blue-50 border border-slate-200 hover:border-blue-300 text-[11px] font-mono text-slate-700 hover:text-blue-700 font-semibold transition flex items-center gap-1.5 cursor-pointer"
            >
              <span className="text-blue-600">[{cit.source_type.toUpperCase()}]</span>
              <span className="truncate max-w-[180px]">{cit.title}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
};
