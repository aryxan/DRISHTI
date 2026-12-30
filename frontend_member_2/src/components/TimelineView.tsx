import React from 'react';
import { Clock, Eye, Sparkles, RefreshCcw, Globe, UserCheck } from 'lucide-react';
import { useIntelligence } from '../context/IntelligenceContext';

export const TimelineView: React.FC = () => {
  const { selectedIncident, timelineByIncident } = useIntelligence();

  if (!selectedIncident) return null;

  const events = timelineByIncident[selectedIncident.incident_id] || [];

  const getEventIcon = (type: string) => {
    switch (type) {
      case 'detection':
        return <Eye className="h-3.5 w-3.5 text-[#175CD3]" />;
      case 'ai_analysis':
        return <Sparkles className="h-3.5 w-3.5 text-[#175999]" />;
      case 'status_change':
        return <RefreshCcw className="h-3.5 w-3.5 text-[#B54708]" />;
      case 'osint_correlation':
        return <Globe className="h-3.5 w-3.5 text-[#067647]" />;
      case 'operator_action':
        return <UserCheck className="h-3.5 w-3.5 text-[#B42318]" />;
      default:
        return <Clock className="h-3.5 w-3.5 text-[#465E73]" />;
    }
  };

  return (
    <div className="flex flex-col bg-white border border-[#E4E7EC] rounded-[12px] overflow-hidden text-[#172C41]">
      {/* Header matching Command Center EventTimeline */}
      <div className="px-5 py-4 border-b border-[#E4E7EC] flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <Clock className="h-4 w-4 text-[#175CD3]" />
          <div>
            <h3 className="text-[16px] font-semibold text-[#101828]">
              EVENT TIMELINE &amp; CHRONOLOGICAL AUDIT TRAIL ({events.length})
            </h3>
            <p className="text-[12px] text-[#667085]">
              Chronological feed of detection, AI reasoning, OSINT and operator audit events.
            </p>
          </div>
        </div>
        <span className="inline-flex items-center px-2.5 py-1 rounded-full border border-[#ABEFC6] bg-[#ECFDF3] text-[#067647] text-[12px] font-medium">
          SORT: CHRONOLOGICAL
        </span>
      </div>

      {/* Table matching Command Center EventTimeline */}
      {events.length === 0 ? (
        <div className="py-12 px-4 text-center text-[13px] text-[#667085]">
          No timeline events recorded.
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse min-w-[720px]">
            <thead>
              <tr className="bg-[#E8EFF7] border-b border-[#D9E2EC] text-[13px] font-semibold text-[#10365B]">
                <th className="py-2.5 px-4">Timestamp</th>
                <th className="py-2.5 px-4">Event Category</th>
                <th className="py-2.5 px-4">Actor</th>
                <th className="py-2.5 px-4">Description</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#D9E2EC] text-[14px]">
              {events.map((evt) => {
                const timeFormatted = new Date(evt.timestamp).toLocaleString(undefined, {
                  month: 'short',
                  day: 'numeric',
                  hour: '2-digit',
                  minute: '2-digit',
                  second: '2-digit',
                });

                return (
                  <tr key={evt.event_id} className="hover:bg-[#F7F9FC] transition-colors">
                    <td className="py-3 px-4 text-[#475467] sa-tabular whitespace-nowrap">
                      {timeFormatted}
                    </td>
                    <td className="py-3 px-4 font-medium text-[#101828] whitespace-nowrap">
                      <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-[#EFF6FF] border border-[#B2DDFF] text-[#175CD3] text-[12px] font-medium uppercase">
                        {getEventIcon(evt.event_type)}
                        <span>{evt.event_type.replace('_', ' ')}</span>
                      </span>
                    </td>
                    <td className="py-3 px-4 font-mono text-[13px] font-medium text-[#172C41] whitespace-nowrap">
                      {evt.actor}
                    </td>
                    <td className="py-3 px-4 text-[#475467]">
                      {evt.description}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
