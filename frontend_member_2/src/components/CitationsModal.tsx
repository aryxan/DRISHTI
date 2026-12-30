import React from 'react';
import { BookOpen, X, ExternalLink } from 'lucide-react';
import { useIntelligence } from '../context/IntelligenceContext';

export const CitationsModal: React.FC = () => {
  const { activeCitation, closeCitation } = useIntelligence();

  if (!activeCitation) return null;

  return (
    <div className="fixed inset-0 z-50 bg-slate-950/60 backdrop-blur-xs flex items-center justify-center p-4 drishti-modal-backdrop-open">
      <div className="bg-white border border-[#D9E2EC] rounded-[12px] max-w-lg w-full p-6 shadow-2xl space-y-4 text-[#172C41] drishti-modal-panel-open">
        <div className="flex items-center justify-between border-b border-[#D9E2EC] pb-3">
          <div className="flex items-center gap-2.5">
            <BookOpen className="h-5 w-5 text-[#175999]" />
            <div>
              <h3 className="text-[16px] font-semibold text-[#101828]">
                CITATION INSPECTOR
              </h3>
              <p className="text-[11px] text-[#465E73]">
                VERIFIED PROVENANCE AUDIT TRAIL
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={closeCitation}
            className="p-1.5 rounded-[8px] text-[#465E73] hover:text-[#101828] hover:bg-[#F3F6FA] transition cursor-pointer"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="space-y-3 text-[13px]">
          <div className="flex items-center justify-between bg-[#F8FAFC] p-3 rounded-[8px] border border-[#D9E2EC]">
            <div>
              <span className="text-[#465E73] uppercase text-[10px] font-semibold block">
                SOURCE TYPE &amp; ID
              </span>
              <span className="text-[#101828] font-mono font-semibold">
                {activeCitation.source_type.toUpperCase()} :: {activeCitation.source_id}
              </span>
            </div>
            {activeCitation.confidence_score && (
              <div className="text-right sa-tabular">
                <span className="text-[#465E73] uppercase text-[10px] font-semibold block">
                  CONFIDENCE
                </span>
                <span className="text-[#067647] font-semibold">
                  {(activeCitation.confidence_score * 100).toFixed(0)}%
                </span>
              </div>
            )}
          </div>

          <div>
            <span className="text-[#465E73] text-[11px] font-semibold uppercase block mb-1">
              CITATION TITLE
            </span>
            <div className="text-[#101828] font-semibold text-[14px] bg-[#F8FAFC] p-3 rounded-[8px] border border-[#D9E2EC]">
              {activeCitation.title}
            </div>
          </div>

          <div>
            <span className="text-[#465E73] text-[11px] font-semibold uppercase block mb-1">
              RAW TELEMETRY / EVIDENCE SNIPPET
            </span>
            <div className="bg-[#0B1220] text-slate-100 border border-[#344b62] rounded-[8px] p-3 font-mono text-[12px] leading-relaxed overflow-x-auto">
              {activeCitation.snippet}
            </div>
          </div>

          <div className="flex items-center justify-between text-[11px] text-[#465E73] pt-2 border-t border-[#E4E7EC]">
            <span className="font-medium sa-tabular">
              TIMESTAMP: {new Date(activeCitation.timestamp).toLocaleString()}
            </span>
            {activeCitation.url && (
              <a
                href={activeCitation.url}
                target="_blank"
                rel="noreferrer"
                className="text-[#175999] hover:underline flex items-center gap-1 font-medium"
              >
                <span>Open Source Link</span>
                <ExternalLink className="h-3 w-3" />
              </a>
            )}
          </div>
        </div>

        <div className="pt-2 flex justify-end">
          <button
            type="button"
            onClick={closeCitation}
            className="h-9 px-4 rounded-[8px] bg-[#175999] hover:bg-[#104779] text-[13px] text-white font-medium cursor-pointer transition"
          >
            CLOSE INSPECTOR
          </button>
        </div>
      </div>
    </div>
  );
};
