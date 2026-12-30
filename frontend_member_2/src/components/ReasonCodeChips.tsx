import React from 'react';
import { Tag } from 'lucide-react';
import { useIntelligence } from '../context/IntelligenceContext';

const REASON_CODE_DESCRIPTIONS: Record<string, string> = {
  ZONE_INTRUSION: 'Target passed virtual intrusion line in restricted perimeter',
  PERIMETER_CROSSING: 'Physical security boundary barrier crossed without authorization badge',
  UNATTENDED_OBJECT: 'Stationary object isolated without human owner for > 180 seconds',
  NIGHTTIME_ANOMALY: 'Activity detected outside standard operational hours (00:00 - 05:00 UTC)',
  SUSPICIOUS_VEHICLE: 'Vehicle idling without active permit in sensitive access corridor',
  UNAUTHORIZED_DWELL: 'Target lingering in restricted spatial area beyond maximum dwell timer',
  PLATE_NOT_REGISTERED: 'ALPR camera check returned 0 records in authorization database',
  CROWD_ANOMALY: 'Spatial crowd density exceeded 3.5 persons per square meter',
  SURGE_DETECTION: 'Sudden high optical flow velocity surge toward turnstile bottlenecks',
  FLOW_BOTTLENECK: 'Throughput capacity degraded by > 50%',
  CROWD_THRESHOLD_EXCEEDED: 'Pedestrian count exceeded safety threshold',
  NO_PARKING_ZONE_STATIONARY: 'Stationary vehicle detected in designated clear emergency lane',
  CATWALK_DIRECTION_REVERSED: 'Subject moving against designated directional corridor flow',
};

export const ReasonCodeChips: React.FC = () => {
  const { selectedIncident, filters, setFilter } = useIntelligence();

  if (!selectedIncident || !selectedIncident.reason_codes) return null;

  const handleChipClick = (code: string) => {
    if (filters.selectedReasonCode === code) {
      setFilter({ selectedReasonCode: null });
    } else {
      setFilter({ selectedReasonCode: code });
    }
  };

  return (
    <div className="flex flex-col gap-5 text-[#172C41]">
      {/* Page Header + Chip Selector Card */}
      <div className="bg-white border border-[#E4E7EC] rounded-[12px] p-5 flex flex-col gap-4">
        <div className="flex items-center justify-between gap-2 pb-3.5 border-b border-[#E4E7EC] flex-wrap">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-[8px] bg-[#EAF2FA] text-[#175999] border border-[#D9E2EC]">
              <Tag className="h-4 w-4" />
            </div>
            <span className="text-[16px] font-semibold text-[#101828]">
              EXPLAINABLE REASON-CODE TAGS ({selectedIncident.reason_codes.length})
            </span>
          </div>
          {filters.selectedReasonCode && (
            <button
              type="button"
              onClick={() => setFilter({ selectedReasonCode: null })}
              className="text-[12px] font-medium text-[#175CD3] hover:underline cursor-pointer"
            >
              Clear Tag Filter (#{filters.selectedReasonCode})
            </button>
          )}
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          {selectedIncident.reason_codes.map((code) => {
            const isSelected = filters.selectedReasonCode === code;
            const description = REASON_CODE_DESCRIPTIONS[code] || 'Inference engine detected anomaly factor';

            return (
              <div key={code} className="relative group">
                <button
                  type="button"
                  onClick={() => handleChipClick(code)}
                  className={`px-3 py-1.5 rounded-[8px] text-[12px] font-mono font-semibold transition border cursor-pointer ${
                    isSelected
                      ? 'bg-[#175999] text-white border-[#175999]'
                      : 'bg-[#F8FAFC] border-[#D9E2EC] hover:border-[#175999] hover:bg-[#EAF2FA] text-[#172C41] hover:text-[#175999]'
                  }`}
                >
                  #{code}
                </button>

                {/* Hover Tooltip */}
                <div className="absolute left-0 bottom-full mb-1.5 hidden group-hover:block z-30 bg-[#10365B] border border-[#0A2036] text-white rounded-[8px] p-2.5 shadow-xl min-w-[220px] text-[12px] pointer-events-none">
                  <span className="font-mono text-[#99D9FA] font-semibold block mb-0.5">#{code}</span>
                  <span className="text-[#E8EEF5]">{description}</span>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Factor Breakdown Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {selectedIncident.reason_codes.map((code) => {
          const isSelected = filters.selectedReasonCode === code;
          const description = REASON_CODE_DESCRIPTIONS[code] || 'Inference engine detected anomaly factor';

          return (
            <button
              key={`card-${code}`}
              type="button"
              onClick={() => handleChipClick(code)}
              className={`text-left p-5 bg-white rounded-[12px] border transition-colors cursor-pointer flex flex-col gap-1.5 ${
                isSelected
                  ? 'border-[#175999] ring-2 ring-[#175999]/20 bg-[#EAF2FA]'
                  : 'border-[#E4E7EC] hover:border-[#175999]/50'
              }`}
            >
              <span className="text-[13px] font-mono font-semibold text-[#175CD3]">#{code}</span>
              <p className="text-[13px] text-[#475467] leading-relaxed">{description}</p>
            </button>
          );
        })}
      </div>
    </div>
  );
};
