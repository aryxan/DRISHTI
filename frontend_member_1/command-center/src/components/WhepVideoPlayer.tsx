import React, { useEffect, useRef, useState } from 'react';
import { AlertTriangle, Radio, RefreshCw } from 'lucide-react';

export type WhepConnectionState =
  | 'connecting'
  | 'playing'
  | 'retrying'
  | 'stopped'
  | 'error';

interface WhepVideoPlayerProps {
  whepUrl: string;
  isLive: boolean;
  zoomLevel?: number;
  cameraName?: string;
}

const ICE_GATHER_TIMEOUT_MS = 1500;
const RETRY_DELAYS_MS = [1500, 2500, 4000, 5000];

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
  cameraName = 'CAM-MOBILE-01',
}) => {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [status, setStatus] = useState<WhepConnectionState>(
    isLive ? 'connecting' : 'stopped'
  );
  const [statusDetail, setStatusDetail] = useState<string>('');

  const isMixedContent =
    typeof window !== 'undefined' &&
    window.location.protocol === 'https:' &&
    whepUrl.startsWith('http://');

  useEffect(() => {
    let cancelled = false;
    let pc: RTCPeerConnection | null = null;
    let sessionUrl: string | null = null;
    let retryTimer: number | null = null;
    let abortController: AbortController | null = null;
    let attempt = 0;

    const clearVideo = () => {
      if (videoRef.current) {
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
      setStatus('stopped');
      setStatusDetail('Camera offline or quarantined');
      return;
    }

    const scheduleRetry = (reason: string, nextState: WhepConnectionState = 'retrying') => {
      if (cancelled) return;
      cleanupConnection();
      setStatus(nextState);
      setStatusDetail(reason);
      const delay = RETRY_DELAYS_MS[Math.min(attempt, RETRY_DELAYS_MS.length - 1)];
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
      setStatus('connecting');
      setStatusDetail('');

      try {
        pc = new RTCPeerConnection({ iceServers: [] });
        pc.addTransceiver('video', { direction: 'recvonly' });

        pc.ontrack = (event) => {
          if (cancelled || !videoRef.current) return;
          const stream = event.streams[0] ?? new MediaStream([event.track]);
          videoRef.current.srcObject = stream;
          void videoRef.current.play().catch(() => {});
          attempt = 0;
          setStatus('playing');
          setStatusDetail('');
        };

        pc.oniceconnectionstatechange = () => {
          if (!pc || cancelled) return;
          const iceState = pc.iceConnectionState;
          if (iceState === 'failed' || iceState === 'closed') {
            scheduleRetry(`ICE ${iceState}`, 'retrying');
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

        if (res.status === 404) {
          scheduleRetry('Stream not yet published (404)', 'retrying');
          return;
        }

        if (!res.ok) {
          scheduleRetry(`WHEP HTTP ${res.status}`, 'error');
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
        const msg = err instanceof Error ? err.message : 'WHEP connection failed';
        scheduleRetry(
          isMixedContent ? 'Blocked by HTTPS mixed-content policy' : msg,
          'error'
        );
      }
    };

    void startWhep();

    return () => {
      cancelled = true;
      cleanupConnection();
    };
  }, [whepUrl, isLive, isMixedContent]);

  return (
    <div className="relative w-full h-full bg-slate-950 overflow-hidden">
      <video
        ref={videoRef}
        autoPlay
        playsInline
        muted
        aria-label={`${cameraName} WebRTC stream`}
        style={zoomLevel !== 1 ? { transform: `scale(${zoomLevel})` } : undefined}
        className={`w-full h-full object-cover transition-transform duration-300 origin-center ${
          status === 'playing' ? 'opacity-100' : 'opacity-0'
        }`}
      />

      {status === 'playing' && (
        <div className="absolute inset-0 bg-gradient-to-t from-black/75 via-transparent to-black/25 pointer-events-none" />
      )}

      {isMixedContent && (
        <div className="absolute inset-x-2.5 bottom-9 z-20 px-2.5 py-1.5 rounded-lg bg-amber-950/95 border border-amber-400/50 text-amber-200 text-[10px] font-mono flex items-start gap-1.5 shadow-lg">
          <AlertTriangle className="w-3.5 h-3.5 text-amber-400 shrink-0 mt-0.5" />
          <span>
            Mixed Content: Page is HTTPS while MediaMTX is HTTP ({whepUrl}). Browser will block
            WHEP unless opened on HTTP or MediaMTX uses HTTPS.
          </span>
        </div>
      )}

      {status !== 'playing' && (
        <div className="absolute inset-0 flex flex-col items-center justify-center bg-slate-950 text-slate-400 gap-2 px-4 text-center pointer-events-none">
          {status === 'connecting' || status === 'retrying' ? (
            <RefreshCw className="w-6 h-6 text-sky-400 animate-spin" />
          ) : (
            <Radio className="w-7 h-7 text-blue-400/80" />
          )}
          <div className="text-xs font-mono font-semibold text-slate-200">
            {status === 'stopped'
              ? 'STREAM STOPPED'
              : status === 'connecting'
              ? 'CONNECTING WHEP...'
              : status === 'retrying'
              ? 'NO SIGNAL • RETRYING'
              : 'NO SIGNAL'}
          </div>
          {statusDetail && (
            <div className="text-[10px] font-mono text-slate-400 max-w-xs truncate">
              {statusDetail}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
