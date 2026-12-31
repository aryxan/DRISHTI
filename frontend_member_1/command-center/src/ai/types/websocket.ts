export type WebSocketMessageType =
  | 'camera.status'
  | 'frame.update'
  | 'event.created'
  | 'incident.created'
  | 'incident.updated'
  | 'ai.analysis.completed'
  | 'system.alert';

export interface WebSocketMessage<T = unknown> {
  message_type: WebSocketMessageType;
  timestamp: string;
  payload: T;
}

export type WSConnectionState =
  | 'CONNECTING'
  | 'OPEN'
  | 'CLOSING'
  | 'CLOSED'
  | 'SIMULATED'
  | 'MOCK_STREAM';

export interface SystemHealthData {
  status: 'healthy' | 'degraded' | 'critical' | 'disconnected';
  service?: string;
  api_latency_ms: number | null;
  fps_global: number | null;
  gpu_utilization_pct: number | null;
  active_cameras_count: number;
  total_cameras_count: number;
  open_incidents_count: number;
  uptime_seconds: number | null;
  checked_at: string;
  error?: string;
}
