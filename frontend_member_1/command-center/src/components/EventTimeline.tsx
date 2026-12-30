import React, { useState } from 'react';
import { useCommandCenter } from '../context/CommandCenterContext';
import { Clock, Radio } from 'lucide-react';
import { formatReadableEventTitle, SeverityBadge } from './ui/CommandPrimitives';

export const EventTimeline: React.FC = () => {
  const { events, cameras, setSelectedCamera, wsState } = useCommandCenter();
  const [limit, setLimit] = useState(15);

  const visibleEvents = events.slice(0, limit);

  return (
    <div className="flex flex-col bg-white border border-[#E4E7EC] rounded-[12px] overflow-hidden">
      {/* Header */}
      <div className="px-5 py-4 border-b border-[#E4E7EC] flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Clock className="w-4 h-4 text-[#175CD3]" />
          <div>
            <h3 className="text-[16px] font-semibold text-[#101828]">
              Recent activity
            </h3>
            <p className="text-[12px] text-[#667085]">
              Chronological feed of detection and system events.
            </p>
          </div>
        </div>
        <div
          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-[12px] font-medium ${
            wsState === 'OPEN'
              ? 'bg-[#ECFDF3] border-[#ABEFC6] text-[#067647]'
              : 'bg-[#F9FAFB] border-[#E4E7EC] text-[#475467]'
          }`}
        >
          <Radio className="w-3.5 h-3.5 shrink-0" />
          <span>{wsState === 'OPEN' ? 'Live stream active' : 'Stream paused'}</span>
        </div>
      </div>

      {events.length === 0 ? (
        <div className="py-12 px-4 text-center text-[13px] text-[#667085]">
          No recent activity recorded yet.
        </div>
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse min-w-[720px]">
              <thead>
                <tr className="bg-[#E8EFF7] border-b border-[#D9E2EC] text-[13px] font-semibold text-[#10365B]">
                  <th className="py-2.5 px-4">Timestamp</th>
                  <th className="py-2.5 px-4">Event category</th>
                  <th className="py-2.5 px-4">Description</th>
                  <th className="py-2.5 px-4">Source</th>
                  <th className="py-2.5 px-4">Severity</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#D9E2EC] text-[14px]">
                {visibleEvents.map((evt, idx) => {
                  const timeFormatted = new Date(evt.timestamp).toLocaleString(undefined, {
                    month: 'short',
                    day: 'numeric',
                    hour: '2-digit',
                    minute: '2-digit',
                    second: '2-digit',
                  });

                  return (
                    <tr
                      key={`${evt.event_id}-${idx}`}
                      onClick={() => {
                        const targetCam = cameras.find((c) => c.camera_id === evt.camera_id);
                        if (targetCam) setSelectedCamera(targetCam);
                      }}
                      className="hover:bg-[#F7F9FC] transition-colors cursor-pointer"
                    >
                      <td className="py-3 px-4 text-[#475467] sa-tabular whitespace-nowrap">
                        {timeFormatted}
                      </td>
                      <td className="py-3 px-4 font-medium text-[#101828]">
                        {formatReadableEventTitle(evt.event_type)}
                      </td>
                      <td className="py-3 px-4 text-[#475467] max-w-md truncate">
                        {evt.description}
                      </td>
                      <td className="py-3 px-4 text-[#475467]">
                        <span>{evt.camera_name}</span>
                        <span className="text-[#667085] text-[12px] ml-1.5">
                          ({evt.location_name})
                        </span>
                      </td>
                      <td className="py-3 px-4">
                        <SeverityBadge severity={evt.severity} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {events.length > limit && (
            <div className="px-5 py-3 border-t border-[#E4E7EC] bg-[#F9FAFB] flex items-center justify-between">
              <span className="text-[12px] text-[#667085] sa-tabular">
                Showing {visibleEvents.length} of {events.length} events
              </span>
              <button
                type="button"
                onClick={() => setLimit((n) => n + 15)}
                className="h-8 px-3 rounded-[6px] border border-[#E4E7EC] bg-white hover:bg-[#F7F9FC] text-[12px] font-medium text-[#344054] cursor-pointer"
              >
                Show more
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
};
