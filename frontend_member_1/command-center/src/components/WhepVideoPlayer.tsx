import React, { useEffect, useRef, useState } from 'react';
import { isMixedContentWhepUrl } from '../config/mediamtx';
import { AlertTriangle, CameraOff, Loader2, RefreshCw, ShieldAlert } from 'lucide-react';

export type WhepConnectionState =
  | 'initialising'
  | 'connecting'
  | 'playing'
  | 'reconnecting'
  | 'unavailable'
  | 'offline'
  | 'access_denied'
  | 'config_error';

interface WhepVideoPlayerProps {
  whepUrl: string;
  isLive: boolean;
  zoomLevel?: number;
  cameraName?: string;
  lastConnectedAt?: string | null;
  onPlaybackStateChange?: (state: WhepConnectionState) => void;
}

const ICE_GATHER_TIMEOUT_MS = 1500;
const RETRY_DELAYS_MS = [2000, 4000, 8000, 12000];

async function waitForIceGathering(pc: RTCPeerConnection): Promise<void> {
  if (pc.iceGatheringState === 'complete') return;
  await new Promise<void>((resolve) => {
    const timer = window.setTimeout(() => {
      pc.removeEventListener('icegatheringstatechange', onStateChange);
      resolve();
    }, ICE_GATHER_TIMEOUT_MS);

    const onStateChange = () => {
      if (pc.iceGatheringState === 'complete') {
        window.clearTimeout(timer);
        pc.removeEventListener('icegatheringstatechange', onStateChange);
        resolve();
      }
    };

    pc.addEventListener('icegatheringstatechange', onStateChange);
  });
}

export const WhepVideoPlayer: React.FC<WhepVideoPlayerProps> = ({
  whepUrl,
  isLive,
  zoomLevel = 1,
  cameraName = 'Camera',
  lastConnectedAt = null,
  onPlaybackStateChange,
}) => {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [status, setStatus] = useState<WhepConnectionState>(
    isLive ? 'initialising' : 'offline'
  );
  const [statusDetail, setStatusDetail] = useState<string>('');
  const [retrySeed, setRetrySeed] = useState(0);

  const isMixedContent = isMixedContentWhepUrl(whepUrl);

  useEffect(() => {
    onPlaybackStateChange?.(status);
  }, [status, onPlaybackStateChange]);

  useEffect(() => {
    let cancelled = false;
    let pc: RTCPeerConnection | null = null;
    let sessionUrl: string | null = null;
    let retryTimer: number | null = null;
    let abortController: AbortController | null = null;
    let attempt = 0;

    const clearVideo = () => {
      if (videoRef.current) {
        const stream = videoRef.current.srcObject as MediaStream | null;
        if (stream) {
          stream.getTracks().forEach((t) => t.stop());
        }
        videoRef.current.srcObject = null;
      }
    };

    const deleteSession = () => {
      if (!sessionUrl) return;
      const target = sessionUrl;
      sessionUrl = null;
      void fetch(target, { method: 'DELETE', keepalive: true }).catch(() => {});
    };

    const cleanupConnection = () => {
      if (retryTimer !== null) {
        window.clearTimeout(retryTimer);
        retryTimer = null;
      }
      if (abortController) {
        abortController.abort();
        abortController = null;
      }
      if (pc) {
        pc.ontrack = null;
        pc.oniceconnectionstatechange = null;
        pc.close();
        pc = null;
      }
      deleteSession();
      clearVideo();
    };

    if (!isLive) {
      cleanupConnection();
      setStatus('offline');
      setStatusDetail('Camera is offline or quarantined.');
      return;
    }

    if (isMixedContent) {
      cleanupConnection();
      setStatus('config_error');
      setStatusDetail(
        'Secure HTTPS streaming endpoint required. Insecure HTTP streams are blocked on this page.'
      );
      return;
    }

    const scheduleRetry = (reason: string, nextState: WhepConnectionState = 'reconnecting') => {
      if (cancelled) return;
      cleanupConnection();
      setStatus(nextState);
      setStatusDetail(reason);
      if (attempt >= RETRY_DELAYS_MS.length) {
        setStatus('unavailable');
        return;
      }
      const delay = RETRY_DELAYS_MS[attempt];
      attempt += 1;
      retryTimer = window.setTimeout(() => {
        if (!cancelled) {
          void startWhep();
        }
      }, delay);
    };

    const startWhep = async () => {
      if (cancelled) return;
      cleanupConnection();
      setStatus(attempt > 0 ? 'reconnecting' : 'connecting');
      setStatusDetail('');

      try {
        pc = new RTCPeerConnection({ iceServers: [] });
        pc.addTransceiver('video', { direction: 'recvonly' });

        pc.ontrack = (event) => {
          if (cancelled || !videoRef.current) return;
          const stream = event.streams[0] ?? new MediaStream([event.track]);
          videoRef.current.srcObject = stream;
          void videoRef.current
            .play()
            .then(() => {
              if (!cancelled) {
                attempt = 0;
                setStatus('playing');
                setStatusDetail('');
              }
            })
            .catch(() => {});
        };

        pc.oniceconnectionstatechange = () => {
          if (!pc || cancelled) return;
          const iceState = pc.iceConnectionState;
          if (iceState === 'failed' || iceState === 'closed') {
            scheduleRetry('Video connection interrupted.', 'reconnecting');
          }
        };

        const offer = await pc.createOffer();
        await pc.setLocalDescription(offer);
        await waitForIceGathering(pc);

        if (cancelled || !pc.localDescription?.sdp) return;

        abortController = new AbortController();
        const res = await fetch(whepUrl, {
          method: 'POST',
          headers: { 'Content-Type': 'application/sdp' },
          body: pc.localDescription.sdp,
          signal: abortController.signal,
        });

        if (cancelled) return;

        if (res.status === 401 || res.status === 403) {
          cleanupConnection();
          setStatus('access_denied');
          setStatusDetail('Access denied by streaming server.');
          return;
        }

        if (res.status === 404) {
          scheduleRetry('Video stream is not currently published.', 'reconnecting');
          return;
        }

        if (!res.ok) {
          scheduleRetry('Unable to establish video stream.', 'reconnecting');
          return;
        }

        const loc = res.headers.get('Location');
        if (loc) {
          try {
            sessionUrl = new URL(loc, whepUrl).toString();
          } catch {
            sessionUrl = loc;
          }
        }

        const answerSdp = await res.text();
        if (cancelled || !pc) return;
        await pc.setRemoteDescription({ type: 'answer', sdp: answerSdp });
      } catch (err) {
        if (cancelled) return;
        if (err instanceof DOMException && err.name === 'AbortError') return;
        scheduleRetry('Video stream is currently unreachable.', 'reconnecting');
      }
    };

    void startWhep();

    return () => {
      cancelled = true;
      cleanupConnection();
    };
  }, [whepUrl, isLive, isMixedContent, retrySeed]);

  const showPlaceholder = status !== 'playing';

  return (
    <div className="relative w-full h-full bg-[#0B1220] flex items-center justify-center overflow-hidden">
      <video
        ref={videoRef}
        autoPlay
        playsInline
        muted
        onPlaying={() => setStatus('playing')}
        className={`w-full h-full object-contain transition-transform duration-200 ${
          status === 'playing' ? 'opacity-100' : 'opacity-0'
        }`}
        style={{ transform: `scale(${zoomLevel})` }}
      />

      {showPlaceholder && (
        <div className="absolute inset-0 flex flex-col items-center justify-center p-5 text-center bg-[#0B1220]/95">
          {status === 'initialising' || status === 'connecting' || status === 'reconnecting' ? (
            <>
              <div className="w-10 h-10 rounded-full border-2 border-[#175CD3]/30 border-t-[#175CD3] animate-spin flex items-center justify-center mb-3" />
              <div className="text-[13px] font-medium text-white">{cameraName}</div>
              <div className="text-[12px] text-[#98A2B3] mt-1">
                {status === 'reconnecting'
                  ? 'Restoring video connection…'
                  : 'Connecting to camera…'}
              </div>
            </>
          ) : status === 'config_error' ? (
            <>
              <div className="w-10 h-10 rounded-full bg-amber-500/15 border border-amber-400/30 flex items-center justify-center mb-3">
                <AlertTriangle className="w-5 h-5 text-amber-400" />
              </div>
              <div className="text-[13px] font-medium text-white">{cameraName}</div>
              <p className="text-[12px] text-[#98A2B3] mt-1 max-w-xs leading-relaxed">
                {statusDetail}
              </p>
              <button
                type="button"
                onClick={() => setRetrySeed((n) => n + 1)}
                className="mt-3 h-8 px-3 inline-flex items-center gap-1.5 rounded-[6px] bg-white/10 hover:bg-white/15 border border-white/15 text-[12px] font-medium text-white transition-colors cursor-pointer"
              >
                <RefreshCw className="w-3.5 h-3.5" />
                Retry
              </button>
            </>
          ) : status === 'access_denied' ? (
            <>
              <div className="w-10 h-10 rounded-full bg-red-500/15 border border-red-400/30 flex items-center justify-center mb-3">
                <ShieldAlert className="w-5 h-5 text-red-400" />
              </div>
              <div className="text-[13px] font-medium text-white">{cameraName}</div>
              <p className="text-[12px] text-[#98A2B3] mt-1 max-w-xs">
                {statusDetail || 'Access denied.'}
              </p>
            </>
          ) : (
            <>
              <div className="w-10 h-10 rounded-full bg-white/5 border border-white/10 flex items-center justify-center mb-3">
                {status === 'unavailable' ? (
                  <Loader2 className="w-5 h-5 text-[#98A2B3] hidden" />
                ) : null}
                <CameraOff className="w-5 h-5 text-[#98A2B3]" />
              </div>
              <div className="text-[13px] font-medium text-white">{cameraName}</div>
              <p className="text-[12px] text-[#98A2B3] mt-1 max-w-xs">
                {status === 'offline' ? 'Camera offline' : 'Video unavailable'}
              </p>
              {lastConnectedAt && (
                <p className="text-[11px] text-[#667085] mt-1 sa-tabular">
                  Last connected: {new Date(lastConnectedAt).toLocaleTimeString()}
                </p>
              )}
              {isLive && (
                <button
                  type="button"
                  onClick={() => setRetrySeed((n) => n + 1)}
                  className="mt-3 h-8 px-3 inline-flex items-center gap-1.5 rounded-[6px] bg-white/10 hover:bg-white/15 border border-white/15 text-[12px] font-medium text-white transition-colors cursor-pointer"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  Retry
                </button>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
};
