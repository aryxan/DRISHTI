export interface MediaMtxConfig {
  mediamtxHost: string;
  mediamtxPort: string;
  streamPath: string;
}

export const MEDIAMTX_STORAGE_KEY = 'drishti_mediamtx_config';

const ENV_WHEP_URL =
  (import.meta.env.VITE_MEDIAMTX_WHEP_URL as string | undefined)?.trim() || '';

export const DEFAULT_MEDIAMTX_CONFIG: MediaMtxConfig = {
  mediamtxHost: '10.39.209.67',
  mediamtxPort: '8889',
  streamPath: 'cam-mobile-01',
};

function sanitizeHost(raw: string | undefined): string {
  const trimmed = (raw || '').trim().replace(/\/+$/, '');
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

function isPrivateOrIpHost(host: string): boolean {
  const clean = host.replace(/^https?:\/\//i, '').split(':')[0];
  return (
    clean === 'localhost' ||
    /^\d{1,3}(\.\d{1,3}){3}$/.test(clean)
  );
}

export function buildWhepUrl(config: MediaMtxConfig): string {
  if (ENV_WHEP_URL) {
    return ENV_WHEP_URL;
  }

  const host = config.mediamtxHost.trim();
  if (host.startsWith('/')) {
    return `${host.replace(/\/+$/, '')}/${config.streamPath}/whep`;
  }
  if (/^https:\/\//i.test(host)) {
    const base = host.replace(/\/+$/, '');
    const hasPort = /:\d+$/.test(base);
    return hasPort || config.mediamtxPort === '443'
      ? `${base}/${config.streamPath}/whep`
      : `${base}:${config.mediamtxPort}/${config.streamPath}/whep`;
  }
  if (/^http:\/\//i.test(host)) {
    const base = host.replace(/\/+$/, '');
    const hasPort = /:\d+$/.test(base);
    return hasPort
      ? `${base}/${config.streamPath}/whep`
      : `${base}:${config.mediamtxPort}/${config.streamPath}/whep`;
  }

  const preferHttps =
    typeof window !== 'undefined' &&
    window.location.protocol === 'https:' &&
    !isPrivateOrIpHost(host);

  const protocol = preferHttps ? 'https' : 'http';
  const portSuffix =
    preferHttps && (config.mediamtxPort === '443' || config.mediamtxPort === '8889')
      ? ''
      : `:${config.mediamtxPort}`;
  return `${protocol}://${host}${portSuffix}/${config.streamPath}/whep`;
}

export function isMixedContentWhepUrl(whepUrl: string): boolean {
  return (
    typeof window !== 'undefined' &&
    window.location.protocol === 'https:' &&
    whepUrl.toLowerCase().startsWith('http://')
  );
}
