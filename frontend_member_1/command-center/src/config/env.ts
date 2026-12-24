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

const rawApiBase = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || '';
const rawWsBase = (import.meta.env.VITE_WS_BASE_URL as string | undefined)?.trim() || '';
const rawApiToken = (import.meta.env.VITE_API_TOKEN as string | undefined)?.trim() || '';
const rawEdgeNodeUrl = (import.meta.env.VITE_EDGE_NODE_URL as string | undefined)?.trim() || '';
const rawMapTileUrl = (import.meta.env.VITE_MAP_TILE_URL as string | undefined)?.trim() || '';
const rawMapAttribution =
  (import.meta.env.VITE_MAP_TILE_ATTRIBUTION as string | undefined)?.trim() || '';
const rawDemoMode = (import.meta.env.VITE_DEMO_MODE as string | undefined)?.trim() || 'false';

export const APP_CONFIG = {
  apiBaseUrl: normalizeBaseUrl(rawApiBase || DEFAULT_API_BASE),
  wsBaseUrl: rawWsBase || deriveWsUrl(rawApiBase || DEFAULT_API_BASE),
  apiToken: rawApiToken,
  edgeNodeUrl: normalizeBaseUrl(rawEdgeNodeUrl || DEFAULT_EDGE_NODE_URL),
  mapTileUrl: rawMapTileUrl || DEFAULT_MAP_TILE_URL,
  mapTileAttribution: rawMapAttribution || DEFAULT_MAP_ATTRIBUTION,
  demoMode: rawDemoMode.toLowerCase() === 'true',
} as const;

export function getAuthToken(): string {
  const localToken =
    typeof window !== 'undefined' ? window.localStorage.getItem('drishti_jwt_token')?.trim() : '';
  if (localToken && !localToken.startsWith('mock-jwt-token')) {
    return localToken;
  }
  return APP_CONFIG.apiToken;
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
      required: true,
    },
  ];
}
