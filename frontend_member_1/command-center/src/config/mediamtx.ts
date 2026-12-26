export interface MediaMtxConfig {
  mediamtxHost: string;
  mediamtxPort: string;
  streamPath: string;
}

export const MEDIAMTX_STORAGE_KEY = 'drishti_mediamtx_config';

export const DEFAULT_MEDIAMTX_CONFIG: MediaMtxConfig = {
  mediamtxHost: '10.39.209.67',
  mediamtxPort: '8889',
  streamPath: 'cam-mobile-01',
};

function sanitizeHost(raw: string | undefined): string {
  const trimmed = (raw || '').trim().replace(/^https?:\/\//i, '').replace(/\/+$/, '');
  return trimmed || DEFAULT_MEDIAMTX_CONFIG.mediamtxHost;
}

function sanitizePort(raw: string | undefined): string {
  const trimmed = (raw || '').trim().replace(/[^0-9]/g, '');
  return trimmed || DEFAULT_MEDIAMTX_CONFIG.mediamtxPort;
}

function sanitizePath(raw: string | undefined): string {
  const trimmed = (raw || '').trim().replace(/^\/+|\/+$/g, '');
  return trimmed || DEFAULT_MEDIAMTX_CONFIG.streamPath;
}

export function getMediaMtxConfig(): MediaMtxConfig {
  if (typeof window === 'undefined') return DEFAULT_MEDIAMTX_CONFIG;
  try {
    const raw = window.localStorage.getItem(MEDIAMTX_STORAGE_KEY);
    if (!raw) return DEFAULT_MEDIAMTX_CONFIG;
    const parsed = JSON.parse(raw) as Partial<MediaMtxConfig>;
    return {
      mediamtxHost: sanitizeHost(parsed.mediamtxHost),
      mediamtxPort: sanitizePort(parsed.mediamtxPort),
      streamPath: sanitizePath(parsed.streamPath),
    };
  } catch {
    return DEFAULT_MEDIAMTX_CONFIG;
  }
}

export function saveMediaMtxConfig(next: Partial<MediaMtxConfig>): MediaMtxConfig {
  const current = getMediaMtxConfig();
  const updated: MediaMtxConfig = {
    mediamtxHost:
      next.mediamtxHost !== undefined ? sanitizeHost(next.mediamtxHost) : current.mediamtxHost,
    mediamtxPort:
      next.mediamtxPort !== undefined ? sanitizePort(next.mediamtxPort) : current.mediamtxPort,
    streamPath:
      next.streamPath !== undefined ? sanitizePath(next.streamPath) : current.streamPath,
  };
  if (typeof window !== 'undefined') {
    window.localStorage.setItem(MEDIAMTX_STORAGE_KEY, JSON.stringify(updated));
  }
  return updated;
}

export function buildWhepUrl(config: MediaMtxConfig): string {
  return `http://${config.mediamtxHost}:${config.mediamtxPort}/${config.streamPath}/whep`;
}
