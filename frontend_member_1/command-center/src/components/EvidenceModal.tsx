import React, { useEffect, useState } from 'react';
import { Film, Loader2, ShieldAlert, X } from 'lucide-react';
import { APP_CONFIG, getAuthToken } from '../config/env';
import { apiService, isRenderableImageUri } from '../services/api';

interface EvidenceModalProps {
  evidenceUri: string | null;
  title: string | null;
  onClose: () => void;
}

const VIDEO_EXT_RE = /\.(mp4|webm)(\?.*)?$/i;

function extractEventIdFromStorageUri(uri: string): string | null {
  const cleaned = uri.trim();
  if (
    cleaned.startsWith('http://') ||
    cleaned.startsWith('https://') ||
    cleaned.startsWith('/api/v1/') ||
    cleaned.startsWith('/evidence/')
  ) {
    return null;
  }
  const lastSegment = cleaned.split('/').pop()?.trim() || '';
  if (!lastSegment) return null;
  return lastSegment.replace(/\.(mp4|webm|jpg|jpeg|png)$/i, '') || null;
}

export const EvidenceModal: React.FC<EvidenceModalProps> = ({
  evidenceUri,
  title,
  onClose,
}) => {
  const [imgFailed, setImgFailed] = useState(false);
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const [blobMime, setBlobMime] = useState<string>('');
  const [isLoadingBlob, setIsLoadingBlob] = useState(false);
  const [blobError, setBlobError] = useState<string | null>(null);

  const storageEventId = evidenceUri ? extractEventIdFromStorageUri(evidenceUri) : null;
  const isBackendEvidencePath = Boolean(
    evidenceUri &&
      (evidenceUri.startsWith('/api/v1/') ||
        evidenceUri.startsWith(`${APP_CONFIG.apiBaseUrl}/api/v1/`) ||
        storageEventId)
  );

  useEffect(() => {
    setImgFailed(false);
    setBlobError(null);
    setBlobMime('');

    if (!evidenceUri || !isBackendEvidencePath) {
      setBlobUrl(null);
      setIsLoadingBlob(false);
      return;
    }

    let cancelled = false;
    let createdBlobUrl: string | null = null;
    const controller = new AbortController();
    setIsLoadingBlob(true);

    const loadEvidence = async () => {
      if (storageEventId) {
        const res = await apiService.fetchEventEvidence(storageEventId, controller.signal);
        if (cancelled) return;
        if (!res.evidence_available || !res.evidence_url) {
          throw new Error('Evidence video is not available');
        }
        if (res.is_blob_url) {
          createdBlobUrl = res.evidence_url;
        }
        setBlobMime(res.mime_type || 'video/mp4');
        setBlobUrl(res.evidence_url);
        return;
      }

      const targetUrl = evidenceUri.startsWith('http')
        ? evidenceUri
        : `${APP_CONFIG.apiBaseUrl}${evidenceUri}`;
      const token = getAuthToken();
      const res = await fetch(targetUrl, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        signal: controller.signal,
      });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      const contentType = (res.headers.get('Content-Type') || '').toLowerCase();
      if (contentType.includes('application/json')) {
        const data = (await res.json()) as {
          evidence_available?: boolean;
          evidence_url?: string | null;
        };
        if (cancelled) return;
        if (!data.evidence_available || !data.evidence_url) {
          throw new Error('Evidence video is not available');
        }
        setBlobMime('video/mp4');
        setBlobUrl(data.evidence_url);
        return;
      }

      const blob = await res.blob();
      if (!blob.size) {
        throw new Error('Empty media payload');
      }
      if (cancelled) return;
      createdBlobUrl = URL.createObjectURL(blob);
      setBlobMime(blob.type || contentType);
      setBlobUrl(createdBlobUrl);
    };

    loadEvidence()
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof DOMException && err.name === 'AbortError') return;
        setBlobError(err instanceof Error ? err.message : 'Unable to load evidence');
        setBlobUrl(null);
      })
      .finally(() => {
        if (!cancelled) setIsLoadingBlob(false);
      });

    return () => {
      cancelled = true;
      controller.abort();
      if (createdBlobUrl) {
        URL.revokeObjectURL(createdBlobUrl);
      }
    };
  }, [evidenceUri, isBackendEvidencePath, storageEventId]);

  if (!evidenceUri) return null;

  const isVideo =
    blobMime.startsWith('video/') ||
    (!isBackendEvidencePath && VIDEO_EXT_RE.test(evidenceUri));
  const resolvedSrc = isBackendEvidencePath ? blobUrl : evidenceUri;
  const canRenderVideo = Boolean(resolvedSrc && isVideo);
  const canRenderImage = Boolean(
    resolvedSrc &&
      !isVideo &&
      !imgFailed &&
      (isBackendEvidencePath || isRenderableImageUri(evidenceUri))
  );

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/40 backdrop-blur-xs animate-in fade-in">
      <div className="bg-white border border-slate-200 rounded-2xl max-w-2xl w-full p-5 shadow-2xl relative text-slate-900">
        <div className="flex items-center justify-between pb-3 border-b border-slate-100">
          <div className="flex items-center gap-2">
            <Film className="w-5 h-5 text-slate-700" />
            <h3 className="text-sm font-bold text-slate-900 font-mono">
              Evidence Forensic Viewer
            </h3>
          </div>
          <button
            onClick={onClose}
            className="p-1 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition-colors cursor-pointer"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="mt-3">
          <p className="text-xs text-slate-900 font-bold">{title}</p>
          <p className="text-[10px] text-slate-500 font-mono mt-0.5 break-all">{evidenceUri}</p>
        </div>

        {/* Evidence Preview Container */}
        <div className="relative aspect-video w-full bg-slate-950 rounded-xl overflow-hidden mt-3 border border-slate-200 flex items-center justify-center">
          {isLoadingBlob ? (
            <div className="flex flex-col items-center justify-center text-slate-300 gap-2">
              <Loader2 className="w-6 h-6 animate-spin text-sky-400" />
              <span className="text-xs font-mono">Loading authenticated evidence...</span>
            </div>
          ) : canRenderVideo && resolvedSrc ? (
            <video
              src={resolvedSrc}
              controls
              autoPlay
              playsInline
              className="w-full h-full object-contain"
            />
          ) : canRenderImage && resolvedSrc ? (
            <img
              src={resolvedSrc}
              alt={title || 'Forensic Evidence'}
              onError={() => setImgFailed(true)}
              className="w-full h-full object-contain"
            />
          ) : (
            <div className="flex flex-col items-center justify-center text-center p-6 gap-2 text-slate-300">
              <Film className="w-8 h-8 text-slate-400" />
              <span className="text-xs font-mono font-semibold">
                {blobError
                  ? `EVIDENCE UNAVAILABLE (${blobError})`
                  : 'FORENSIC URI REFERENCE (NO INLINE MEDIA PREVIEW)'}
              </span>
              <span className="text-[11px] font-mono text-slate-400 break-all max-w-md">
                {evidenceUri}
              </span>
            </div>
          )}
        </div>

        <div className="mt-4 pt-3 border-t border-slate-100 flex items-center justify-between text-xs text-slate-600 font-mono">
          <span className="flex items-center gap-1.5 text-slate-800 font-medium">
            <ShieldAlert className="w-4 h-4 text-emerald-600" /> Evidence URI &amp; Integrity Metadata
          </span>
          <button
            onClick={onClose}
            className="px-4 py-1.5 bg-slate-900 hover:bg-slate-800 text-white rounded-lg transition-colors cursor-pointer shadow-xs font-medium"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );
};
