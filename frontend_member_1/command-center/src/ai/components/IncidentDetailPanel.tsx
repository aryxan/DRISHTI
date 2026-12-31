import React from 'react';
import { useIntelligence } from '../context/IntelligenceContext';
import type { NavTab } from './AppShell';
import { AISummaryCard } from './AISummaryCard';
import { ThreatScoreExplanation } from './ThreatScoreExplanation';
import { ThreatScoreRingCard } from './ThreatScoreRingCard';
import { ReasonCodeChips } from './ReasonCodeChips';
import { TrackTrajectoryOverlay } from './TrackTrajectoryOverlay';
import { EvidencePreview } from './EvidencePreview';
import { TimelineView } from './TimelineView';
import { OSINTContextCards } from './OSINTContextCards';
import { StaleAnalysisBanner, LoadingSkeleton, ErrorBanner } from './StateIndicators';

interface IncidentDetailPanelProps {
  activeTab: NavTab;
}

export const IncidentDetailPanel: React.FC<IncidentDetailPanelProps> = ({ activeTab }) => {
  const { selectedIncident, isLoading, error, isDetailLoading } = useIntelligence();

  if (isLoading) return <LoadingSkeleton />;

  if (error) return <ErrorBanner message={error} />;

  if (!selectedIncident) {
    return null;
  }

  return (
    <div className="flex flex-col gap-4">
      {/* Stale AI Analysis Banner (if status updated or data stale) */}
      <StaleAnalysisBanner />

      {/* 4. Selected Tab View Area */}
      <div className="space-y-4">
        {isDetailLoading && (
          <div className="flex items-center justify-center p-3 text-xs font-mono text-blue-700 font-bold gap-2 bg-blue-50/70 rounded-xl border border-blue-200">
            <span className="h-2 w-2 rounded-full bg-blue-600 animate-ping" />
            <span>Fetching deep AI reasoning telemetry for {selectedIncident.incident_id}...</span>
          </div>
        )}

        {activeTab === 'overview' && (
          <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_270px] 2xl:grid-cols-[minmax(0,1fr)_290px] gap-4 items-start">
            <AISummaryCard />
            <ThreatScoreRingCard />
          </div>
        )}

        {activeTab === 'reasons' && <ReasonCodeChips />}

        {activeTab === 'threat' && <ThreatScoreExplanation />}

        {activeTab === 'spatial' && (
          <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            <TrackTrajectoryOverlay />
            <EvidencePreview />
          </div>
        )}

        {activeTab === 'osint' && <OSINTContextCards />}

        {activeTab === 'timeline' && <TimelineView />}
      </div>
    </div>
  );
};
