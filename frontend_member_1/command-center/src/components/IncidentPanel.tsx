import type { EvidencePreview } from './EvidenceModal';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useCommandCenter } from '../context/CommandCenterContext';
import { apiService } from '../services/api';
import type { IncidentCardData, IncidentSeverity, IncidentStatus } from '../types/incident';
import {
  formatReadableEventTitle,
  IncidentStatusBadge,
  parseAiAssessment,
  SeverityBadge,
  SkeletonBlock,
} from './ui/CommandPrimitives';
import {
  AlertCircle,
  ArrowUp,
  Check,
  CheckCircle2,
  Copy,
  Eye,
  FileSearch,
  Film,
  KeyRound,
  Loader2,
  MapPin,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Video,
  X,
} from 'lucide-react';

interface IncidentPanelProps {
  onViewEvidence: (media: EvidencePreview) => void;
  onOpenAuth?: () => void;
}

export const IncidentPanel: React.FC<IncidentPanelProps> = ({ onViewEvidence, onOpenAuth }) => {
  const {
    incidents,
    cameras,
    incidentsError,
    authRequired,
    isLoading,
    selectedIncident,
    newlyReceivedIds,
    setSelectedIncident,
    filterSeverity,
    setFilterSeverity,
    filterStatus,
    setFilterStatus,
    acknowledgeIncident,
    updateIncidentStatus,
    refreshData,
  } = useCommandCenter();

  const [searchQuery, setSearchQuery] = useState('');
  const [cameraFilter, setCameraFilter] = useState<string>('ALL');
  const [sortBy, setSortBy] = useState<'newest' | 'threat'>('newest');
  const [actionBusy, setActionBusy] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [showRawAi, setShowRawAi] = useState(false);
  const [evidenceReloadTick, setEvidenceReloadTick] = useState(0);
  const [previewUrl, setPreviewUrl] = useState('');
  const [convert, setConvert] = useState(false);
  const [previewStatus, setPreviewStatus] = useState('Preparing a compatible video preview…');
  const [evidencePlayback, setEvidencePlayback] = useState<{
    url: string | null;
    loading: boolean;
    error: string | null;
    expiresIn: number;
    mimeType: string;
  }>({
    url: null,
    loading: false,
    error: null,
    expiresIn: 0,
    mimeType: 'video/mp4',
  });

  const listRef = useRef<HTMLDivElement>(null);
  const [isScrolledDown, setIsScrolledDown] = useState(false);
  const [pendingNewCount, setPendingNewCount] = useState(0);
  const prevTopIncidentIdRef = useRef<string | null>(null);

  const filteredIncidents = useMemo(() => {
    const list = incidents.filter((inc) => {
      if (filterSeverity !== 'ALL' && inc.severity !== filterSeverity) return false;
      if (filterStatus !== 'ALL' && inc.status !== filterStatus) return false;
      if (cameraFilter !== 'ALL' && inc.camera_id !== cameraFilter) return false;
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase();
        const readableTitle = formatReadableEventTitle(inc.title || inc.event_type).toLowerCase();
        return (
          readableTitle.includes(q) ||
          inc.title.toLowerCase().includes(q) ||
          inc.location_name.toLowerCase().includes(q) ||
          inc.camera_id.toLowerCase().includes(q) ||
          inc.incident_id.toLowerCase().includes(q) ||
          inc.reason_codes.some((r) => r.toLowerCase().includes(q))
        );
      }
      return true;
    });

    if (sortBy === 'threat') {
      return [...list].sort((a, b) => (b.threat_score ?? -1) - (a.threat_score ?? -1));
    }
    return [...list].sort(
      (a, b) => new Date(b.timestamp_start).getTime() - new Date(a.timestamp_start).getTime()
    );
  }, [incidents, filterSeverity, filterStatus, cameraFilter, searchQuery, sortBy]);

  // Select first incident only when nothing is selected yet; never override an active selection
  useEffect(() => {
    if (!selectedIncident && filteredIncidents.length > 0) {
      setSelectedIncident(filteredIncidents[0]);
    }
  }, [selectedIncident, filteredIncidents, setSelectedIncident]);

  // Track incoming incidents while user is scrolled down or reading an older incident
  useEffect(() => {
    const topId = incidents[0]?.incident_id || null;
    if (
      prevTopIncidentIdRef.current &&
      topId &&
      topId !== prevTopIncidentIdRef.current &&
      (isScrolledDown || (selectedIncident && selectedIncident.incident_id !== topId))
    ) {
      setPendingNewCount((c) => c + 1);
    }
    prevTopIncidentIdRef.current = topId;
  }, [incidents, isScrolledDown, selectedIncident]);

  const hasActiveFilters =
    filterSeverity !== 'ALL' ||
    filterStatus !== 'ALL' ||
    cameraFilter !== 'ALL' ||
    searchQuery.trim() !== '';

  const clearFilters = () => {
    setFilterSeverity('ALL');
    setFilterStatus('ALL');
    setCameraFilter('ALL');
    setSearchQuery('');
  };

  const openCount = incidents.filter((i) => i.status === 'open').length;

  const activeDetail: IncidentCardData | null = useMemo(() => {
    if (!selectedIncident) return filteredIncidents[0] || null;
    return (
      incidents.find((i) => i.incident_id === selectedIncident.incident_id) ||
      selectedIncident
    );
  }, [selectedIncident, incidents, filteredIncidents]);

  const activeCameraName = useMemo(() => {
    if (!activeDetail) return '';
    return (
      cameras.find((c) => c.camera_id === activeDetail.camera_id)?.camera_name ||
      activeDetail.camera_id
    );
  }, [activeDetail, cameras]);

  const aiParsed = useMemo(() => {
    if (!activeDetail?.ai_analysis_json) return null;
    const raw = activeDetail.ai_analysis_json;
    if (typeof raw === 'string') return parseAiAssessment(raw);
    const parts = [
      raw.summary ? `Summary: ${raw.summary}` : '',
      raw.explanation ? `Observed activity: ${raw.explanation}` : '',
      raw.recommended_review ? `Recommended: ${raw.recommended_review}` : '',
    ]
      .filter(Boolean)
      .join('\n');
    return parseAiAssessment(parts || JSON.stringify(raw, null, 2));
  }, [activeDetail]);

  const handleCopy = (label: string, val: string) => {
    if (!val) return;
    void navigator.clipboard.writeText(val);
    setCopiedId(label);
    window.setTimeout(() => setCopiedId((curr) => (curr === label ? null : curr)), 1800);
  };

  const activeEventId = activeDetail?.event_id || activeDetail?.incident_id || '';
  const activeEvidenceUri = activeDetail?.evidence_uri?.trim() || '';

  useEffect(() => {
    if (!convert || !evidencePlayback.url) return;
    const controller = new AbortController();
    let localUrl: string | undefined;
    const url = evidencePlayback.url;
    setPreviewStatus('Preparing a compatible video preview…');
    void import('../services/videoPreview')
      .then(module => module.makePreview(url, controller.signal, setPreviewStatus))
      .then(blob => {
        if (controller.signal.aborted) return;
        localUrl = URL.createObjectURL(blob);
        setPreviewUrl(localUrl);
      })
      .catch(error => {
        if (controller.signal.aborted) return;
        setEvidencePlayback(prev => ({
          ...prev, url: null, error: error instanceof Error && !(error instanceof TypeError)
            ? error.message : 'Could not read the clip. Check the link and storage permissions.',
        }));
      });
    return () => {
      controller.abort();
      if (localUrl) URL.revokeObjectURL(localUrl);
    };
  }, [convert, evidencePlayback.url]);

  useEffect(() => {
    setConvert(false);
    setPreviewUrl('');
    if (!activeEventId || !activeEvidenceUri || authRequired) {
      setEvidencePlayback({
        url: null,
        loading: false,
        error: null,
        expiresIn: 0,
        mimeType: 'video/mp4',
      });
      return;
    }

    let cancelled = false;
    let blobUrlToRevoke: string | null = null;
    const controller = new AbortController();

    setEvidencePlayback((prev) => ({
      ...prev,
      url: null,
      loading: true,
      error: null,
    }));

    apiService
      .fetchEventEvidence(activeEventId, controller.signal)
      .then((res) => {
        if (cancelled) {
          if (res.is_blob_url && res.evidence_url) URL.revokeObjectURL(res.evidence_url);
          return;
        }
        if (res.is_blob_url && res.evidence_url) {
          blobUrlToRevoke = res.evidence_url;
        }
        // Older APIs report direct HTTPS links as unavailable.
        const url = res.evidence_available ? res.evidence_url :
          activeEvidenceUri.startsWith('https://') ? activeEvidenceUri : null;
        setEvidencePlayback({
          url,
          loading: false,
          error: url ? null : 'Recording not found in storage. Check the camera upload and object path.',
          expiresIn: res.expires_in,
          mimeType: /\.(png|jpe?g|webp|gif)([?#]|$)/i.test(url || '') ? 'image/*' : res.mime_type || 'video/mp4',
        });
      })
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof DOMException && err.name === 'AbortError') return;
        setEvidencePlayback({
          url: null,
          loading: false,
          error: err instanceof Error ? err.message : 'Unable to load evidence video.',
          expiresIn: 0,
          mimeType: 'video/mp4',
        });
      });

    return () => {
      cancelled = true;
      controller.abort();
      if (blobUrlToRevoke) {
        URL.revokeObjectURL(blobUrlToRevoke);
      }
    };
  }, [activeEventId, activeEvidenceUri, authRequired, evidenceReloadTick]);

  const handleAcknowledge = async (inc: IncidentCardData) => {
    setActionBusy('ack');
    try {
      await acknowledgeIncident(inc.incident_id);
    } finally {
      setActionBusy(null);
    }
  };

  const handleStatusChange = async (inc: IncidentCardData, status: IncidentStatus) => {
    setActionBusy(status);
    try {
      await updateIncidentStatus(inc.incident_id, status);
    } finally {
      setActionBusy(null);
    }
  };

  return (
    <div className="w-full flex flex-col gap-5">
      {/* Page Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-[24px] sm:text-[26px] font-semibold text-[#101828]">
            Active incidents
          </h1>
          <p className="text-[14px] text-[#475467] mt-0.5">
            Monitor, triage, and review security events in real time.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-[#EFF6FF] border border-[#B2DDFF] text-[#175CD3] text-[12px] font-medium sa-tabular">
            {openCount} awaiting review
          </span>
          <span className="inline-flex items-center px-3 py-1.5 rounded-full bg-white border border-[#E4E7EC] text-[#475467] text-[12px] font-medium sa-tabular">
            {incidents.length} total
          </span>
          <button
            type="button"
            onClick={() => refreshData()}
            disabled={isLoading}
            className="h-9 px-3.5 inline-flex items-center gap-1.5 rounded-[8px] border border-[#E4E7EC] bg-white hover:bg-[#F7F9FC] text-[13px] font-medium text-[#344054] transition-colors cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {/* Split View: 40% Queue / 60% Details */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        {/* LEFT PANEL — Incident Queue */}
        <div className="lg:col-span-5 bg-white border border-[#E4E7EC] rounded-[12px] overflow-hidden flex flex-col lg:max-h-[calc(100vh-210px)]">
          {/* Filters Toolbar */}
          <div className="p-4 border-b border-[#E4E7EC] space-y-3 bg-[#F9FAFB]">
            <div className="relative">
              <Search className="w-4 h-4 text-[#667085] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="text"
                placeholder="Search incidents, camera, or location…"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                aria-label="Search incidents"
                className="w-full h-9 bg-white border border-[#D0D5DD] focus:border-[#175CD3] focus:ring-2 focus:ring-[#175CD3]/15 rounded-[8px] pl-9 pr-8 text-[13px] text-[#101828] placeholder:text-[#98A2B3] focus:outline-none"
              />
              {searchQuery && (
                <button
                  type="button"
                  onClick={() => setSearchQuery('')}
                  aria-label="Clear incident search"
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[#667085] hover:text-[#101828] cursor-pointer"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
              <select
                value={filterSeverity}
                onChange={(e) => setFilterSeverity(e.target.value as IncidentSeverity | 'ALL')}
                aria-label="Filter by severity"
                className="h-8 px-2.5 rounded-[6px] border border-[#D0D5DD] bg-white text-[12px] text-[#344054] focus:outline-none focus:border-[#175CD3]"
              >
                <option value="ALL">All severities</option>
                <option value="critical">Critical</option>
                <option value="high">High</option>
                <option value="medium">Medium</option>
                <option value="low">Low</option>
              </select>

              <select
                value={filterStatus}
                onChange={(e) => setFilterStatus(e.target.value as IncidentStatus | 'ALL')}
                aria-label="Filter by status"
                className="h-8 px-2.5 rounded-[6px] border border-[#D0D5DD] bg-white text-[12px] text-[#344054] focus:outline-none focus:border-[#175CD3]"
              >
                <option value="ALL">All statuses</option>
                <option value="open">Awaiting review</option>
                <option value="acknowledged">Acknowledged</option>
                <option value="investigating">Investigating</option>
                <option value="review">In review</option>
                <option value="resolved">Resolved</option>
              </select>

              <select
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value as 'newest' | 'threat')}
                aria-label="Sort incidents"
                className="h-8 px-2.5 rounded-[6px] border border-[#D0D5DD] bg-white text-[12px] text-[#344054] focus:outline-none focus:border-[#175CD3] col-span-2 sm:col-span-1"
              >
                <option value="newest">Sort: Newest</option>
                <option value="threat">Sort: Threat score</option>
              </select>
            </div>

            {cameras.length > 0 && (
              <div className="flex items-center justify-between gap-2">
                <select
                  value={cameraFilter}
                  onChange={(e) => setCameraFilter(e.target.value)}
                  aria-label="Filter by camera"
                  className="h-8 flex-1 px-2.5 rounded-[6px] border border-[#D0D5DD] bg-white text-[12px] text-[#344054] focus:outline-none focus:border-[#175CD3]"
                >
                  <option value="ALL">All cameras</option>
                  {cameras.map((c) => (
                    <option key={c.camera_id} value={c.camera_id}>
                      {c.camera_name} ({c.camera_id})
                    </option>
                  ))}
                </select>

                {hasActiveFilters && (
                  <button
                    type="button"
                    onClick={clearFilters}
                    className="h-8 px-2.5 rounded-[6px] text-[12px] font-medium text-[#175CD3] hover:bg-[#EFF6FF] transition-colors cursor-pointer shrink-0"
                  >
                    Clear filters
                  </button>
                )}
              </div>
            )}
          </div>

          {/* Pending New Incidents Pill */}
          {pendingNewCount > 0 && (
            <div className="px-4 py-2 bg-[#EFF6FF] border-b border-[#B2DDFF] flex items-center justify-between">
              <span className="text-[12px] font-medium text-[#175CD3]">
                {pendingNewCount} new {pendingNewCount === 1 ? 'incident' : 'incidents'} received
              </span>
              <button
                type="button"
                onClick={() => {
                  listRef.current?.scrollTo({ top: 0, behavior: 'smooth' });
                  if (filteredIncidents[0]) setSelectedIncident(filteredIncidents[0]);
                  setPendingNewCount(0);
                }}
                className="inline-flex items-center gap-1 text-[12px] font-medium text-[#175CD3] hover:underline cursor-pointer"
              >
                <ArrowUp className="w-3.5 h-3.5" />
                Jump to latest
              </button>
            </div>
          )}

          {/* Queue List */}
          <div
            ref={listRef}
            onScroll={(e) => {
              setIsScrolledDown(e.currentTarget.scrollTop > 40);
            }}
            className="flex-1 overflow-y-auto divide-y divide-[#E4E7EC]"
          >
            {incidentsError ? (
              <div className="py-12 px-4 flex flex-col items-center justify-center text-center gap-3">
                <AlertCircle className="w-6 h-6 text-[#B54708]" />
                <p className="text-[13px] text-[#475467] max-w-sm">
                  {authRequired
                    ? 'Sign in to view active security incidents.'
                    : 'Unable to load incidents right now.'}
                </p>
                <div className="flex items-center gap-2">
                  {authRequired && onOpenAuth && (
                    <button
                      type="button"
                      onClick={onOpenAuth}
                      className="h-8 inline-flex items-center gap-1.5 px-3 rounded-[6px] bg-[#175CD3] text-white text-[12px] font-medium cursor-pointer"
                    >
                      <KeyRound className="w-3.5 h-3.5" />
                      Sign in
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => refreshData()}
                    className="h-8 inline-flex items-center gap-1.5 px-3 rounded-[6px] border border-[#E4E7EC] bg-white text-[#344054] text-[12px] font-medium cursor-pointer"
                  >
                    Retry
                  </button>
                </div>
              </div>
            ) : isLoading && incidents.length === 0 ? (
              <div className="p-4 space-y-3">
                {[1, 2, 3, 4].map((i) => (
                  <div key={i} className="p-3 border border-[#E4E7EC] rounded-[8px] space-y-2">
                    <SkeletonBlock className="h-4 w-44" />
                    <SkeletonBlock className="h-3 w-32" />
                  </div>
                ))}
              </div>
            ) : filteredIncidents.length === 0 ? (
              <div className="py-14 px-4 text-center">
                <FileSearch className="w-7 h-7 text-[#98A2B3] mx-auto mb-2" />
                <p className="text-[13px] font-medium text-[#344054]">No matching incidents</p>
                <p className="text-[12px] text-[#667085] mt-1">
                  Try adjusting your search or filter criteria.
                </p>
              </div>
            ) : (
              filteredIncidents.map((inc) => {
                const isSelected = activeDetail?.incident_id === inc.incident_id;
                const isNew = newlyReceivedIds.has(inc.incident_id);
                const camName =
                  cameras.find((c) => c.camera_id === inc.camera_id)?.camera_name ||
                  inc.camera_id;
                return (
                  <button
                    key={inc.incident_id}
                    type="button"
                    onClick={() => setSelectedIncident(inc)}
                    className={`w-full text-left p-4 transition-colors cursor-pointer block ${
                      isSelected
                        ? 'bg-[#EFF6FF]/70 border-l-2 border-l-[#175CD3]'
                        : 'bg-white hover:bg-[#F7F9FC]'
                    } ${isNew ? 'cc-new-highlight' : ''}`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="text-[14px] font-semibold text-[#101828] leading-snug">
                        {formatReadableEventTitle(inc.title || inc.event_type)}
                      </span>
                      <SeverityBadge severity={inc.severity} />
                    </div>

                    <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px] text-[#475467]">
                      <span className="inline-flex items-center gap-1">
                        <Video className="w-3.5 h-3.5 text-[#667085]" />
                        {camName}
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <MapPin className="w-3.5 h-3.5 text-[#667085]" />
                        {inc.location_name || 'Monitored zone'}
                      </span>
                    </div>

                    <div className="mt-2.5 flex items-center justify-between gap-2">
                      <IncidentStatusBadge status={inc.status} />
                      <div className="flex items-center gap-3 text-[12px] text-[#667085] sa-tabular">
                        {inc.threat_score !== null && (
                          <span className="font-medium text-[#344054]">
                            Score: {inc.threat_score}/100
                          </span>
                        )}
                        <span>
                          {new Date(inc.timestamp_start).toLocaleTimeString(undefined, {
                            hour: '2-digit',
                            minute: '2-digit',
                          })}
                        </span>
                      </div>
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </div>

        {/* RIGHT PANEL — Incident Details */}
        <div className="lg:col-span-7 bg-white border border-[#E4E7EC] rounded-[12px] overflow-hidden">
          {!activeDetail ? (
            <div className="py-20 px-6 text-center text-[13px] text-[#667085]">
              Select an incident from the queue to inspect details and AI assessment.
            </div>
          ) : (
            <div className="divide-y divide-[#E4E7EC]">
              {/* Detail Header */}
              <div className="p-5 sm:p-6 flex flex-wrap items-start justify-between gap-4">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2 mb-2">
                    <SeverityBadge severity={activeDetail.severity} size="md" />
                    <IncidentStatusBadge status={activeDetail.status} size="md" />
                    {activeDetail.human_review_required && (
                      <span className="inline-flex items-center px-2.5 py-1 rounded-full bg-[#F9FAFB] border border-[#E4E7EC] text-[12px] font-medium text-[#475467]">
                        Verification required
                      </span>
                    )}
                  </div>
                  <h2 className="text-[20px] font-semibold text-[#101828]">
                    {formatReadableEventTitle(activeDetail.title || activeDetail.event_type)}
                  </h2>
                  <p className="text-[13px] text-[#475467] mt-1">
                    {activeCameraName} · {activeDetail.location_name || 'Monitored zone'} ·{' '}
                    <span className="sa-tabular">
                      {new Date(activeDetail.timestamp_start).toLocaleString(undefined, {
                        dateStyle: 'medium',
                        timeStyle: 'short',
                      })}
                    </span>
                  </p>
                </div>

                {/* Authorised Response Actions */}
                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  {activeDetail.evidence_uri && (
                    <button
                      type="button"
                      disabled={!evidencePlayback.url || evidencePlayback.loading || (convert && !previewUrl)}
                      onClick={() => onViewEvidence({
                        url: previewUrl || evidencePlayback.url!,
                        title: formatReadableEventTitle(activeDetail.title || activeDetail.event_type),
                        mimeType: evidencePlayback.mimeType,
                        converted: Boolean(previewUrl),
                      })}
                      className="h-9 px-3.5 inline-flex items-center gap-1.5 rounded-[8px] border border-[#E4E7EC] bg-white hover:bg-[#F7F9FC] text-[13px] font-medium text-[#344054] transition-colors cursor-pointer"
                    >
                      <Eye className="w-4 h-4 text-[#175CD3]" />
                      <span>View evidence</span>
                    </button>
                  )}

                  {activeDetail.status === 'open' && (
                    <button
                      type="button"
                      disabled={actionBusy !== null}
                      onClick={() => handleAcknowledge(activeDetail)}
                      className="h-9 px-3.5 inline-flex items-center gap-1.5 rounded-[8px] bg-[#175CD3] hover:bg-[#1849A9] disabled:opacity-60 text-white text-[13px] font-medium transition-colors cursor-pointer"
                    >
                      <CheckCircle2 className="w-4 h-4" />
                      <span>{actionBusy === 'ack' ? 'Acknowledging…' : 'Acknowledge'}</span>
                    </button>
                  )}

                  {activeDetail.status !== 'resolved' && (
                    <button
                      type="button"
                      disabled={actionBusy !== null}
                      onClick={() => handleStatusChange(activeDetail, 'resolved')}
                      className="h-9 px-3.5 inline-flex items-center gap-1.5 rounded-[8px] border border-[#ABEFC6] bg-[#ECFDF3] hover:bg-[#D1FADF] disabled:opacity-60 text-[#067647] text-[13px] font-medium transition-colors cursor-pointer"
                    >
                      <ShieldCheck className="w-4 h-4" />
                      <span>{actionBusy === 'resolved' ? 'Updating…' : 'Resolve'}</span>
                    </button>
                  )}
                </div>
              </div>

              {/* Key Metrics Row */}
              <div className="grid grid-cols-2 sm:grid-cols-4 divide-y sm:divide-y-0 sm:divide-x divide-[#E4E7EC] bg-[#F9FAFB]">
                <div className="p-4">
                  <div className="text-[12px] text-[#667085]">Threat score</div>
                  <div className="text-[18px] font-semibold text-[#101828] mt-0.5 sa-tabular">
                    {activeDetail.threat_score !== null
                      ? `${activeDetail.threat_score} / 100`
                      : 'Pending'}
                  </div>
                </div>
                <div className="p-4">
                  <div className="text-[12px] text-[#667085]">Detection confidence</div>
                  <div className="text-[18px] font-semibold text-[#101828] mt-0.5 sa-tabular">
                    {Math.round(activeDetail.confidence * 100)}%
                  </div>
                </div>
                <div className="p-4">
                  <div className="text-[12px] text-[#667085]">Camera</div>
                  <div className="text-[14px] font-medium text-[#101828] mt-1 truncate">
                    {activeCameraName}
                  </div>
                </div>
                <div className="p-4">
                  <div className="text-[12px] text-[#667085]">Location</div>
                  <div className="text-[14px] font-medium text-[#101828] mt-1 truncate">
                    {activeDetail.location_name || 'Monitored zone'}
                  </div>
                </div>
              </div>

              {/* Evidence Playback */}
              {activeDetail.evidence_uri && (
                <div className="p-5 sm:p-6 border-b border-[#E4E7EC] space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Film className="w-4 h-4 text-[#175CD3]" />
                      <h3 className="text-[15px] font-semibold text-[#101828]">
                        Evidence playback
                      </h3>
                      {previewUrl && <span className="text-xs text-slate-600">Compatibility preview · Video only</span>}
                      {evidencePlayback.expiresIn > 0 && evidencePlayback.url && (
                        <span className="text-[11px] font-medium text-[#475467] bg-[#F2F4F7] px-2 py-0.5 rounded-full">
                          Signed URL ({evidencePlayback.expiresIn}s)
                        </span>
                      )}
                    </div>
                    <button
                      type="button"
                      onClick={() => setEvidenceReloadTick((t) => t + 1)}
                      disabled={evidencePlayback.loading}
                      className="inline-flex items-center gap-1.5 text-[12px] font-medium text-[#175CD3] hover:underline disabled:opacity-50 cursor-pointer"
                    >
                      <RefreshCw className={`w-3.5 h-3.5 ${evidencePlayback.loading ? 'animate-spin' : ''}`} />
                      <span>Refresh link</span>
                    </button>
                  </div>

                  <div className="relative aspect-video w-full bg-[#0B1220] rounded-[10px] overflow-hidden border border-[#E4E7EC] flex items-center justify-center">
                    {evidencePlayback.loading ? (
                      <div className="flex flex-col items-center justify-center gap-2 text-slate-300">
                        <Loader2 className="w-6 h-6 animate-spin text-[#60A5FA]" />
                        <span className="text-[12px]">Loading authenticated evidence…</span>
                      </div>
                    ) : convert && !previewUrl && evidencePlayback.url ? (
                      <div className="flex flex-col items-center justify-center gap-2 text-slate-200">
                        <Loader2 className="w-5 h-5 animate-spin text-[#60A5FA]" />
                        <span role="status" className="text-sm">{previewStatus}</span>
                      </div>
                    ) : evidencePlayback.url && evidencePlayback.mimeType.startsWith('image/') ? (
                      <img
                        src={evidencePlayback.url}
                        referrerPolicy="no-referrer"
                        onError={() => setEvidencePlayback(prev => ({
                          ...prev, url: null, error: 'The image could not be loaded. Refresh the link.',
                        }))}
                        alt={formatReadableEventTitle(activeDetail.title || activeDetail.event_type)}
                        className="w-full h-full object-contain"
                      />
                    ) : evidencePlayback.url ? (
                      <video
                        key={previewUrl || evidencePlayback.url}
                        src={previewUrl || evidencePlayback.url}
                        onError={event => {
                          const code = event.currentTarget.error?.code;
                          if (!convert && (code === 3 || code === 4)) setConvert(true);
                          else setEvidencePlayback(prev => ({
                            ...prev, url: null, error: 'Playback failed. Refresh the link and try again.',
                          }));
                        }}
                        controls
                        playsInline
                        preload="metadata"
                        className="w-full h-full object-contain"
                      />
                    ) : (
                      <div className="flex flex-col items-center justify-center text-center p-4 gap-1.5 text-slate-300">
                        <Film className="w-6 h-6 text-slate-400" />
                        <span className="text-[13px] font-medium">
                          {evidencePlayback.error || 'Evidence video unavailable'}
                        </span>
                        <span className="text-[11px] font-mono text-slate-400 break-all max-w-lg">
                          {activeDetail.evidence_uri.split('?')[0]}
                        </span>
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* AI Assessment */}
              <div className="p-5 sm:p-6 space-y-4">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Sparkles className="w-4 h-4 text-[#175CD3]" />
                    <h3 className="text-[15px] font-semibold text-[#101828]">
                      AI assessment
                    </h3>
                  </div>
                  {aiParsed && (
                    <button
                      type="button"
                      onClick={() => setShowRawAi((v) => !v)}
                      className="text-[12px] font-medium text-[#175CD3] hover:underline cursor-pointer"
                    >
                      {showRawAi ? 'Hide original text' : 'View original assessment'}
                    </button>
                  )}
                </div>

                {!aiParsed ? (
                  <p className="text-[13px] text-[#667085] bg-[#F9FAFB] border border-[#E4E7EC] rounded-[8px] p-4">
                    Automated assessment is pending or not available for this event. Review the
                    associated camera footage to verify.
                  </p>
                ) : (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                    <div className="sm:col-span-2 p-4 rounded-[8px] bg-[#F9FAFB] border border-[#E4E7EC]">
                      <div className="text-[12px] font-medium text-[#475467]">Summary</div>
                      <p className="text-[14px] text-[#101828] mt-1 leading-relaxed">
                        {aiParsed.summary}
                      </p>
                    </div>

                    {aiParsed.observedActivity && (
                      <div className="p-3.5 rounded-[8px] bg-white border border-[#E4E7EC]">
                        <div className="text-[12px] font-medium text-[#475467]">
                          Observed activity
                        </div>
                        <p className="text-[13px] text-[#344054] mt-1 leading-relaxed">
                          {aiParsed.observedActivity}
                        </p>
                      </div>
                    )}

                    {aiParsed.recommendedReview && (
                      <div className="p-3.5 rounded-[8px] bg-[#EFF6FF]/60 border border-[#B2DDFF]">
                        <div className="text-[12px] font-medium text-[#175CD3]">
                          Recommended review
                        </div>
                        <p className="text-[13px] text-[#101828] mt-1 leading-relaxed">
                          {aiParsed.recommendedReview}
                        </p>
                      </div>
                    )}

                    {aiParsed.missingInfo && (
                      <div className="sm:col-span-2 p-3.5 rounded-[8px] bg-[#FFFAEB] border border-[#FEDF89]">
                        <div className="text-[12px] font-medium text-[#B54708]">
                          Missing information
                        </div>
                        <p className="text-[13px] text-[#475467] mt-1 leading-relaxed">
                          {aiParsed.missingInfo}
                        </p>
                      </div>
                    )}

                    {showRawAi && (
                      <div className="sm:col-span-2 p-3.5 rounded-[8px] bg-[#F9FAFB] border border-[#E4E7EC]">
                        <div className="text-[11px] font-medium text-[#667085] mb-1">
                          Original assessment record
                        </div>
                        <pre className="text-[12px] font-mono text-[#344054] whitespace-pre-wrap break-words">
                          {aiParsed.rawText}
                        </pre>
                      </div>
                    )}
                  </div>
                )}

                {activeDetail.reason_codes.length > 0 && (
                  <div className="pt-2">
                    <div className="text-[12px] font-medium text-[#475467] mb-2">
                      Detection indicators
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {activeDetail.reason_codes.map((code) => (
                        <span
                          key={code}
                          className="px-2.5 py-1 rounded-[6px] bg-[#F7F9FC] border border-[#E4E7EC] text-[12px] text-[#344054]"
                        >
                          {code.replace(/_/g, ' ')}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              {/* Secondary Technical Identifiers */}
              <div className="p-5 sm:px-6 bg-[#F9FAFB]">
                <div className="text-[12px] font-medium text-[#475467] mb-2.5">
                  Reference identifiers
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-[12px]">
                  <div className="flex items-center justify-between gap-2 px-3 py-2 rounded-[6px] bg-white border border-[#E4E7EC]">
                    <span className="text-[#667085]">Incident ID</span>
                    <div className="flex items-center gap-1.5 min-w-0">
                      <span className="font-mono text-[#101828] truncate">
                        {activeDetail.incident_id}
                      </span>
                      <button
                        type="button"
                        onClick={() => handleCopy('incident', activeDetail.incident_id)}
                        aria-label="Copy incident ID"
                        className="p-1 text-[#667085] hover:text-[#101828] cursor-pointer"
                      >
                        {copiedId === 'incident' ? (
                          <Check className="w-3.5 h-3.5 text-[#067647]" />
                        ) : (
                          <Copy className="w-3.5 h-3.5" />
                        )}
                      </button>
                    </div>
                  </div>

                  <div className="flex items-center justify-between gap-2 px-3 py-2 rounded-[6px] bg-white border border-[#E4E7EC]">
                    <span className="text-[#667085]">Event ID</span>
                    <div className="flex items-center gap-1.5 min-w-0">
                      <span className="font-mono text-[#101828] truncate">
                        {activeDetail.event_id || activeDetail.incident_id}
                      </span>
                      <button
                        type="button"
                        onClick={() =>
                          handleCopy('event', activeDetail.event_id || activeDetail.incident_id)
                        }
                        aria-label="Copy event ID"
                        className="p-1 text-[#667085] hover:text-[#101828] cursor-pointer"
                      >
                        {copiedId === 'event' ? (
                          <Check className="w-3.5 h-3.5 text-[#067647]" />
                        ) : (
                          <Copy className="w-3.5 h-3.5" />
                        )}
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
