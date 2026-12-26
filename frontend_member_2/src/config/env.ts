export interface ConfigCheckItem {
  key: string;
  label: string;
  status: 'configured' | 'defaulted' | 'missing';
  detail: string;
  required: boolean;
}

const DEFAULT_API_BASE = 'https://drishti-backend-bihp.onrender.com';
const DEFAULT_EDGE_NODE_URL = 'https://drishti-edge-camera-node.ai.studio';
const DEFAULT_MAP_TILE_URL = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
const DEFAULT_MAP_ATTRIBUTION = '&copy; OpenStreetMap contributors';
export const JWT_STORAGE_KEY = 'drishti_jwt_token';

function normalizeBaseUrl(url: string): string {
  return url.trim().replace(/\/+$/, '');
}

function deriveWsUrl(apiBase: string): string {
  const normalized = normalizeBaseUrl(apiBase);
  if (normalized.startsWith('https://')) {
    return `wss://${normalized.slice('https://'.length)}/ws/alerts`;
  }
  if (normalized.startsWith('http://')) {
    return `ws://${normalized.slice('http://'.length)}/ws/alerts`;
  }
  return 'wss://drishti-backend-bihp.onrender.com/ws/alerts';
}

export function sanitizeToken(raw: string | undefined | null): string {
  if (!raw) return '';
  let cleaned = raw.trim();
  if (
    (cleaned.startsWith('"') && cleaned.endsWith('"')) ||
    (cleaned.startsWith("'") && cleaned.endsWith("'"))
  ) {
    cleaned = cleaned.slice(1, -1).trim();
  }
  cleaned = cleaned.replace(/^bearer\s+/i, '').trim();
  const lowered = cleaned.toLowerCase();
  if (
    lowered.startsWith('mock-jwt-token') ||
    lowered.startsWith('drishti-jwt-') ||
    lowered.startsWith('dummy-') ||
    lowered === 'placeholder'
  ) {
    return '';
  }
  return cleaned;
}

const rawApiBase = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || '';
const rawWsBase = (import.meta.env.VITE_WS_BASE_URL as string | undefined)?.trim() || '';
const rawApiToken = sanitizeToken(import.meta.env.VITE_API_TOKEN as string | undefined);
const rawEdgeNodeUrl = (import.meta.env.VITE_EDGE_NODE_URL as string | undefined)?.trim() || '';
const rawMapTileUrl = (import.meta.env.VITE_MAP_TILE_URL as string | undefined)?.trim() || '';
const rawMapAttribution =
  (import.meta.env.VITE_MAP_TILE_ATTRIBUTION as string | undefined)?.trim() || '';
const rawDemoMode = (import.meta.env.VITE_DEMO_MODE as string | undefined)?.trim() || 'true';

export const APP_CONFIG = {
  apiBaseUrl: normalizeBaseUrl(rawApiBase || DEFAULT_API_BASE),
  wsBaseUrl: rawWsBase || deriveWsUrl(rawApiBase || DEFAULT_API_BASE),
  apiToken: rawApiToken,
  edgeNodeUrl: normalizeBaseUrl(rawEdgeNodeUrl || DEFAULT_EDGE_NODE_URL),
  mapTileUrl: rawMapTileUrl || DEFAULT_MAP_TILE_URL,
  mapTileAttribution: rawMapAttribution || DEFAULT_MAP_ATTRIBUTION,
  demoMode: rawDemoMode.toLowerCase() === 'true',
} as const;

// Seed localStorage from VITE_API_TOKEN on startup if no manual override exists
if (typeof window !== 'undefined' && APP_CONFIG.apiToken) {
  const existing = sanitizeToken(window.localStorage.getItem(JWT_STORAGE_KEY));
  if (!existing) {
    window.localStorage.setItem(JWT_STORAGE_KEY, APP_CONFIG.apiToken);
  }
}

export function getAuthToken(): string {
  if (typeof window !== 'undefined') {
    const localToken = sanitizeToken(window.localStorage.getItem(JWT_STORAGE_KEY));
    if (localToken) {
      return localToken;
    }
  }
  return APP_CONFIG.apiToken;
}

export function setStoredAuthToken(token: string): string {
  const cleaned = sanitizeToken(token);
  if (typeof window !== 'undefined') {
    if (cleaned) {
      window.localStorage.setItem(JWT_STORAGE_KEY, cleaned);
    } else if (APP_CONFIG.apiToken) {
      window.localStorage.setItem(JWT_STORAGE_KEY, APP_CONFIG.apiToken);
    } else {
      window.localStorage.removeItem(JWT_STORAGE_KEY);
    }
  }
  return cleaned || APP_CONFIG.apiToken;
}

export function getConfigChecks(): ConfigCheckItem[] {
  const hasRuntimeToken = Boolean(getAuthToken());

  return [
    {
      key: 'VITE_API_BASE_URL',
      label: 'Backend API',
      status: rawApiBase ? 'configured' : 'defaulted',
      detail: APP_CONFIG.apiBaseUrl,
      required: true,
    },
    {
      key: 'VITE_WS_BASE_URL',
      label: 'Alerts WebSocket',
      status: rawWsBase ? 'configured' : 'defaulted',
      detail: APP_CONFIG.wsBaseUrl,
      required: true,
    },
    {
      key: 'VITE_API_TOKEN',
      label: 'Bearer JWT',
      status: hasRuntimeToken ? 'configured' : 'missing',
      detail: hasRuntimeToken ? 'Token loaded (redacted)' : 'Not set (required for protected endpoints)',
      required: false,
    },
    {
      key: 'VITE_EDGE_NODE_URL',
      label: 'Edge Camera Node',
      status: rawEdgeNodeUrl ? 'configured' : 'defaulted',
      detail: APP_CONFIG.edgeNodeUrl,
      required: true,
    },
    {
      key: 'VITE_MAP_TILE_URL',
      label: 'Map Tiles',
      status: rawMapTileUrl ? 'configured' : 'defaulted',
      detail: APP_CONFIG.mapTileUrl,
      required: false,
    },
  ];
}
