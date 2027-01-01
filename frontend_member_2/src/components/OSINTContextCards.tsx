import React, { useEffect, useState } from 'react';
import { ShieldCheck, AlertCircle, ExternalLink, Hash, Clock } from 'lucide-react';
import { useIntelligence } from '../context/IntelligenceContext';

function formatOnlinePostTimestamp(
  isoTimestamp: string | undefined | null,
  nowMs: number
): { formatted: string; relative: string; iso: string } | null {
  if (!isoTimestamp) return null;
  const parsed = new Date(isoTimestamp);
  const ms = parsed.getTime();
  if (Number.isNaN(ms)) return null;

  const formatted = parsed.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });

  const diffSec = Math.max(0, Math.floor((nowMs - ms) / 1000));
  let relative: string;
  if (diffSec < 60) {
    relative = 'Just now';
  } else if (diffSec < 3600) {
    relative = `${Math.floor(diffSec / 60)}m ago`;
  } else if (diffSec < 86_400) {
    const hrs = Math.floor(diffSec / 3600);
    const mins = Math.floor((diffSec % 3600) / 60);
    relative = mins > 0 && hrs < 6 ? `${hrs}h ${mins}m ago` : `${hrs}h ago`;
  } else {
    relative = `${Math.floor(diffSec / 86_400)}d ago`;
  }

  return { formatted, relative, iso: parsed.toISOString() };
}

export const OSINTContextCards: React.FC = () => {
  const { selectedIncident, osintContextByIncident } = useIntelligence();
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    const timer = window.setInterval(() => setNowMs(Date.now()), 30_000);
    return () => window.clearInterval(timer);
  }, []);

  if (!selectedIncident) return null;

  const osintContext = osintContextByIncident[selectedIncident.incident_id];
  const cards = osintContext?.cards || [];
  const verifiedCount = cards.filter((c) => c.verification_status === 'verified').length;
  const avgRelevance =
    cards.length > 0
      ? Math.round(cards.reduce((sum, c) => sum + c.relevance_score, 0) / cards.length)
      : 0;

  return (
    <div className="flex flex-col gap-5 text-[#172C41]">
      {/* Page Header (Matches Command Center ReportsView Template) */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-[24px] sm:text-[26px] font-semibold text-[#101828]">
            OSINT INTELLIGENCE STREAM &amp; CONTEXT CARDS
          </h1>
          <p className="text-[14px] text-[#475467] mt-0.5">
            Correlated Open Source Threat Feeds &amp; Public Records
          </p>
        </div>
        <span className="h-9 px-3.5 inline-flex items-center rounded-[8px] border border-[#D9E2EC] bg-white text-[13px] font-semibold text-[#175999] sa-tabular">
          {cards.length} FEEDS LINKED
        </span>
      </div>

      {/* Summary Cards (Matches Command Center ReportsView 4-column grid) */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="p-5 bg-white border border-[#E4E7EC] rounded-[12px]">
          <div className="text-[13px] font-medium text-[#475467]">Linked feeds</div>
          <div className="text-[28px] font-semibold text-[#101828] mt-1 sa-tabular">
            {cards.length}
          </div>
          <div className="text-[12px] text-[#667085] mt-1">Correlated intelligence items</div>
        </div>

        <div className="p-5 bg-white border border-[#E4E7EC] rounded-[12px]">
          <div className="text-[13px] font-medium text-[#475467]">Verified sources</div>
          <div className="text-[28px] font-semibold text-[#067647] mt-1 sa-tabular">
            {verifiedCount}
          </div>
          <div className="text-[12px] text-[#667085] mt-1">Confirmed open-source feeds</div>
        </div>

        <div className="p-5 bg-white border border-[#E4E7EC] rounded-[12px]">
          <div className="text-[13px] font-medium text-[#475467]">Average relevance</div>
          <div className="text-[28px] font-semibold text-[#175CD3] mt-1 sa-tabular">
            {avgRelevance}%
          </div>
          <div className="text-[12px] text-[#667085] mt-1">Semantic context match</div>
        </div>

        <div className="p-5 bg-white border border-[#E4E7EC] rounded-[12px]">
          <div className="text-[13px] font-medium text-[#475467]">Pending verification</div>
          <div className="text-[28px] font-semibold text-[#B54708] mt-1 sa-tabular">
            {cards.length - verifiedCount}
          </div>
          <div className="text-[12px] text-[#667085] mt-1">Unverified / external alerts</div>
        </div>
      </div>

      {/* Global Threat Correlation Banner */}
      {osintContext?.global_threat_correlation && (
        <div className="bg-[#EAF2FA] border border-[#B2DDFF] rounded-[12px] p-4 flex items-start gap-3 text-[13px] text-[#172C41]">
          <ShieldCheck className="h-5 w-5 text-[#175999] shrink-0 mt-0.5" />
          <div>
            <span className="text-[11px] font-semibold uppercase tracking-wider text-[#175999] block mb-0.5">
              CROSS-SOURCE CORRELATION
            </span>
            <span className="font-medium">{osintContext.global_threat_correlation}</span>
          </div>
        </div>
      )}

      {/* OSINT Context Cards Grid */}
      <div className="bg-white border border-[#E4E7EC] rounded-[12px] p-5">
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {cards.length === 0 ? (
            <div className="col-span-full text-center py-10 text-[#667085] text-[13px]">
              No OSINT context cards correlated for this incident.
            </div>
          ) : (
            cards.map((card) => {
              const isVerified = card.verification_status === 'verified';
              const postedTime = formatOnlinePostTimestamp(card.published_at, nowMs);

              return (
                <div
                  key={card.card_id}
                  className="bg-white border border-[#E4E7EC] hover:border-[#175999]/50 rounded-[12px] p-4 flex flex-col justify-between gap-3 transition-colors"
                >
                  <div>
                    <div className="flex items-center justify-between gap-2 mb-2.5 text-[11px]">
                      <span className="px-2 py-0.5 rounded-[6px] bg-[#EAF2FA] text-[#175999] border border-[#D9E2EC] font-semibold uppercase">
                        {card.category.replace('_', ' ')}
                      </span>
                      <div className="flex items-center gap-2 sa-tabular">
                        <span className="text-[#465E73] font-medium">
                          RELEVANCE: <strong className="text-[#175999]">{card.relevance_score}%</strong>
                        </span>
                        <span
                          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full font-medium border ${
                            isVerified
                              ? 'bg-[#ECFDF3] text-[#067647] border-[#ABEFC6]'
                              : 'bg-[#FFFAEB] text-[#B54708] border-[#FEDF89]'
                          }`}
                        >
                          {isVerified ? <ShieldCheck className="h-3 w-3" /> : <AlertCircle className="h-3 w-3" />}
                          {card.verification_status.toUpperCase()}
                        </span>
                      </div>
                    </div>

                    <h4 className="text-[14px] font-semibold text-[#101828] mb-2 leading-snug">
                      {card.title}
                    </h4>
                    <div className="bg-[#F8FAFC] border border-[#D9E2EC] rounded-[8px] p-3">
                      <p className="text-[13px] text-[#465E73] leading-relaxed line-clamp-3">
                        &ldquo;{card.content_snippet}&rdquo;
                      </p>
                    </div>

                    {postedTime && (
                      <div className="mt-2.5 flex items-center justify-between gap-2 text-[11px] text-[#465E73] sa-tabular">
                        <span className="inline-flex items-center gap-1.5">
                          <Clock className="h-3.5 w-3.5 text-[#175999] shrink-0" />
                          <span>
                            Posted online:{' '}
                            <time dateTime={postedTime.iso} title={postedTime.iso} className="font-medium text-[#172C41]">
                              {postedTime.formatted}
                            </time>
                          </span>
                        </span>
                        <span className="px-2 py-0.5 rounded-full bg-[#F3F6FA] border border-[#D9E2EC] text-[10px] font-medium text-[#465E73]">
                          {postedTime.relative}
                        </span>
                      </div>
                    )}
                  </div>

                  <div className="pt-2.5 border-t border-[#E4E7EC] flex items-center justify-between text-[11px] text-[#465E73] gap-2 flex-wrap">
                    <div className="flex items-center gap-1.5 min-w-0">
                      <span className="text-[#101828] font-semibold truncate">{card.source_name}</span>
                      {card.author_or_handle && <span className="truncate">({card.author_or_handle})</span>}
                    </div>

                    <div className="flex items-center gap-2">
                      {card.tags.map((t) => (
                        <span key={t} className="flex items-center text-[#667085]">
                          <Hash className="h-3 w-3" />
                          {t}
                        </span>
                      ))}
                      {card.url && (
                        <a
                          href={card.url}
                          target="_blank"
                          rel="noreferrer"
                          className="text-[#175999] hover:underline flex items-center gap-0.5 font-medium"
                        >
                          <ExternalLink className="h-3.5 w-3.5" />
                        </a>
                      )}
                    </div>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
};
