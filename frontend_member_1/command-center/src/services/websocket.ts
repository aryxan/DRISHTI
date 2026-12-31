import { APP_CONFIG, getAuthToken } from '../config/env';
import type { WebSocketMessage, WSConnectionState } from '../types/websocket';

type MessageHandler = (msg: WebSocketMessage) => void;
type RawMessageHandler = (raw: Record<string, unknown>) => void;
type StateHandler = (state: WSConnectionState) => void;
type LatencyHandler = (latencyMs: number | null) => void;
type ReconnectHandler = () => void;

const INITIAL_RECONNECT_MS = 1500;
const MAX_RECONNECT_MS = 30000;
const HEARTBEAT_INTERVAL_MS = 25000;
const HEARTBEAT_TIMEOUT_MS = 8000;
const MAX_SEEN_KEYS = 500;

export class CommandCenterWebSocket {
  private socket: WebSocket | null = null;
  private messageListeners: Set<MessageHandler> = new Set();
  private rawListeners: Set<RawMessageHandler> = new Set();
  private stateListeners: Set<StateHandler> = new Set();
  private latencyListeners: Set<LatencyHandler> = new Set();
  private reconnectListeners: Set<ReconnectHandler> = new Set();

  private reconnectTimer: number | null = null;
  private heartbeatTimer: number | null = null;
  private pongTimeoutTimer: number | null = null;
  private mockIntervalTimer: number | null = null;

  private state: WSConnectionState = 'CLOSED';
  private manualMockMode: boolean = APP_CONFIG.demoMode;
  private reconnectAttempts = 0;
  private hasConnectedOnce = false;
  private pingSentAt = 0;
  private latencyMs: number | null = null;
  private activeToken = '';
  private seenKeys: string[] = [];
  private seenSet: Set<string> = new Set();

  constructor() {
    if (typeof window !== 'undefined') {
      window.addEventListener('online', this.handleNetworkOnline);
      window.addEventListener('offline', this.handleNetworkOffline);
      document.addEventListener('visibilitychange', this.handleVisibilityChange);
      if (getAuthToken()) {
        this.connect();
      }
    }
  }

  private handleNetworkOnline = (): void => {
    if (this.state !== 'OPEN') {
      this.reconnectNow();
    }
  };

  private handleNetworkOffline = (): void => {
    this.stopHeartbeat();
    if (this.reconnectTimer) {
      window.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.socket) {
      this.socket.close();
      this.socket = null;
    }
    this.setLatency(null);
    this.setState('CLOSED');
  };

  private handleVisibilityChange = (): void => {
    if (typeof document !== 'undefined' && !document.hidden) {
      if (navigator.onLine && this.state !== 'OPEN' && getAuthToken()) {
        this.reconnectNow();
      } else if (this.state === 'OPEN') {
        this.sendPing();
      }
    }
  };

  private isDuplicate(raw: Record<string, unknown>): boolean {
    const keyParts: string[] = [];
    if (typeof raw.seq === 'number') {
      keyParts.push(`seq:${raw.seq}`);
    }
    if (typeof raw.event_id === 'string' && raw.event_id) {
      keyParts.push(`evt:${raw.event_id}`);
    }
    if (keyParts.length === 0) return false;
    const key = keyParts.join('|');
    if (this.seenSet.has(key)) return true;
    this.seenSet.add(key);
    this.seenKeys.push(key);
    if (this.seenKeys.length > MAX_SEEN_KEYS) {
      const oldest = this.seenKeys.shift();
      if (oldest) this.seenSet.delete(oldest);
    }
    return false;
  }

  private normalizeIncomingMessage(raw: Record<string, unknown>): WebSocketMessage {
    if (typeof raw.message_type === 'string' && 'payload' in raw) {
      return raw as unknown as WebSocketMessage;
    }

    const timestamp =
      typeof raw.server_time === 'string'
        ? raw.server_time
        : typeof raw.timestamp === 'string'
        ? raw.timestamp
        : new Date().toISOString();

    const seq = typeof raw.seq === 'number' ? raw.seq : undefined;
    const eventId = typeof raw.event_id === 'string' ? raw.event_id : undefined;

    if (raw.type === 'frame_update' && typeof raw.camera_id === 'string') {
      return { message_type: 'frame.update', timestamp, payload: raw, seq, event_id: eventId };
    }

    if (raw.type === 'ai_analysis_completed') {
      return { message_type: 'ai.analysis.completed', timestamp, payload: raw, seq, event_id: eventId };
    }

    if (raw.type === 'incident_updated') {
      return { message_type: 'incident.updated', timestamp, payload: raw, seq, event_id: eventId };
    }

    if (
      raw.type === 'incident_created' ||
      'incident_id' in raw ||
      ('id' in raw && 'event_type' in raw)
    ) {
      return { message_type: 'incident.created', timestamp, payload: raw, seq, event_id: eventId };
    }

    if ('event_id' in raw && 'camera_id' in raw) {
      return { message_type: 'event.created', timestamp, payload: raw, seq, event_id: eventId };
    }

    if ('camera_id' in raw && ('stream_status' in raw || 'fps' in raw)) {
      return { message_type: 'camera.status', timestamp, payload: raw, seq, event_id: eventId };
    }

    return { message_type: 'system.alert', timestamp, payload: raw, seq, event_id: eventId };
  }

  private startHeartbeat(): void {
    this.stopHeartbeat();
    this.sendPing();
    this.heartbeatTimer = window.setInterval(() => {
      this.sendPing();
    }, HEARTBEAT_INTERVAL_MS);
  }

  private stopHeartbeat(): void {
    if (this.heartbeatTimer !== null) {
      window.clearInterval(this.heartbeatTimer);
      this.heartbeatTimer = null;
    }
    if (this.pongTimeoutTimer !== null) {
      window.clearTimeout(this.pongTimeoutTimer);
      this.pongTimeoutTimer = null;
    }
  }

  private sendPing(): void {
    if (!this.socket || this.socket.readyState !== WebSocket.OPEN) return;
    try {
      this.pingSentAt = performance.now();
      this.socket.send('ping');
      if (this.pongTimeoutTimer !== null) {
        window.clearTimeout(this.pongTimeoutTimer);
      }
      // Measure latency if server replies with pong; do not force-close an OPEN socket
      // if an upstream proxy or older backend does not echo pong frames.
      this.pongTimeoutTimer = window.setTimeout(() => {
        this.pongTimeoutTimer = null;
        this.setLatency(null);
      }, HEARTBEAT_TIMEOUT_MS);
    } catch {
      // Ignore send errors; onclose handles reconnect
    }
  }

  public connect(): void {
    if (this.manualMockMode && APP_CONFIG.demoMode) {
      this.startMockStream();
      return;
    }

    if (typeof navigator !== 'undefined' && !navigator.onLine) {
      this.setState('CLOSED');
      return;
    }

    const token = getAuthToken();
    if (!token) {
      this.setState('CLOSED');
      return;
    }

    if (
      this.socket &&
      this.activeToken === token &&
      (this.socket.readyState === WebSocket.OPEN || this.socket.readyState === WebSocket.CONNECTING)
    ) {
      return;
    }

    if (this.socket) {
      this.socket.close();
      this.socket = null;
    }

    this.activeToken = token;
    this.setState('CONNECTING');
    try {
      // Keep bearer credentials out of proxy and server URL logs.
      this.socket = new WebSocket(APP_CONFIG.wsBaseUrl, ['drishti', `bearer.${token}`]);

      this.socket.onopen = () => {
        const wasReconnect = this.hasConnectedOnce;
        this.hasConnectedOnce = true;
        this.reconnectAttempts = 0;
        this.stopMockStream();
        this.setState('OPEN');
        this.startHeartbeat();
        if (wasReconnect) {
          this.reconnectListeners.forEach((fn) => fn());
        }
      };

      this.socket.onmessage = (event) => {
        try {
          const parsed = JSON.parse(event.data) as Record<string, unknown>;
          if (parsed.type === 'session_revoked') {
            window.dispatchEvent(
              new CustomEvent('drishti:session-revoked', { detail: parsed })
            );
            this.disconnect();
            return;
          }

          if (parsed.type === 'pong') {
            if (this.pongTimeoutTimer !== null) {
              window.clearTimeout(this.pongTimeoutTimer);
              this.pongTimeoutTimer = null;
            }
            if (this.pingSentAt > 0) {
              this.setLatency(Math.max(1, Math.round(performance.now() - this.pingSentAt)));
            }
            return;
          }

          if (this.isDuplicate(parsed)) {
            return;
          }

          this.rawListeners.forEach((fn) => fn(parsed));

          // Broadcast notifications are handled by NotificationBell via rawListeners
          if (
            parsed.type === 'security_broadcast' ||
            parsed.type === 'security_broadcast_deleted'
          ) {
            return;
          }

          const normalized = this.normalizeIncomingMessage(parsed);
          this.emitMessage(normalized);
        } catch (err) {
          console.error('[WebSocket] Malformed message received:', err);
        }
      };

      this.socket.onerror = () => {
        this.socket?.close();
      };

      this.socket.onclose = () => {
        this.stopHeartbeat();
        this.socket = null;
        this.setLatency(null);
        this.setState('CLOSED');
        this.scheduleReconnect();
      };
    } catch {
      this.stopHeartbeat();
      this.setState('CLOSED');
      this.scheduleReconnect();
    }
  }

  public syncAuthToken(): void {
    const token = getAuthToken();
    if (!token) {
      this.disconnect();
      return;
    }
    if (token !== this.activeToken || this.state === 'CLOSED') {
      this.reconnectNow();
    }
  }

  public disconnect(): void {
    this.stopHeartbeat();
    if (this.reconnectTimer) {
      window.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    this.activeToken = '';
    if (this.socket) {
      this.socket.close();
      this.socket = null;
    }
    this.setLatency(null);
    this.setState('CLOSED');
  }

  public reconnectNow(): void {
    if (this.reconnectTimer) {
      window.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    this.reconnectAttempts = 0;
    if (this.socket) {
      this.socket.close();
      this.socket = null;
    }
    this.connect();
  }

  public setMockMode(enabled: boolean): void {
    if (enabled && !APP_CONFIG.demoMode) {
      return;
    }
    this.manualMockMode = enabled;
    if (enabled) {
      this.stopHeartbeat();
      if (this.socket) {
        this.socket.close();
        this.socket = null;
      }
      this.startMockStream();
    } else {
      this.stopMockStream();
      this.connect();
    }
  }

  private scheduleReconnect(): void {
    if (
      this.reconnectTimer ||
      (this.manualMockMode && APP_CONFIG.demoMode) ||
      !getAuthToken() ||
      (typeof navigator !== 'undefined' && !navigator.onLine)
    ) {
      return;
    }
    const baseDelay = Math.min(
      INITIAL_RECONNECT_MS * Math.pow(2, this.reconnectAttempts),
      MAX_RECONNECT_MS
    );
    // Add +/- 25% jitter to avoid thundering herd on backend restarts
    const jitter = baseDelay * (0.75 + Math.random() * 0.5);
    this.reconnectAttempts += 1;
    this.reconnectTimer = window.setTimeout(() => {
      this.reconnectTimer = null;
      if (!this.manualMockMode && this.state !== 'OPEN') {
        this.connect();
      }
    }, Math.round(jitter));
  }

  private startMockStream(): void {
    if (!APP_CONFIG.demoMode || this.mockIntervalTimer) return;
    this.setState('MOCK_STREAM');

    this.mockIntervalTimer = window.setInterval(() => {
      const msg: WebSocketMessage = {
        message_type: 'camera.status',
        timestamp: new Date().toISOString(),
        payload: {
          camera_id: 'CAM-MOBILE-01',
          stream_status: 'online',
          fps: 24,
          active_track_count: 1,
        },
      };
      this.emitMessage(msg);
    }, 15000);
  }

  private stopMockStream(): void {
    if (this.mockIntervalTimer) {
      clearInterval(this.mockIntervalTimer);
      this.mockIntervalTimer = null;
    }
  }

  private setState(state: WSConnectionState): void {
    this.state = state;
    this.stateListeners.forEach((fn) => fn(state));
  }

  private setLatency(ms: number | null): void {
    this.latencyMs = ms;
    this.latencyListeners.forEach((fn) => fn(ms));
  }

  private emitMessage(msg: WebSocketMessage): void {
    this.messageListeners.forEach((fn) => fn(msg));
  }

  public onMessage(handler: MessageHandler): () => void {
    this.messageListeners.add(handler);
    return () => this.messageListeners.delete(handler);
  }

  public onRawMessage(handler: RawMessageHandler): () => void {
    this.rawListeners.add(handler);
    return () => this.rawListeners.delete(handler);
  }

  public onStateChange(handler: StateHandler): () => void {
    this.stateListeners.add(handler);
    handler(this.state);
    return () => this.stateListeners.delete(handler);
  }

  public onLatencyChange(handler: LatencyHandler): () => void {
    this.latencyListeners.add(handler);
    handler(this.latencyMs);
    return () => this.latencyListeners.delete(handler);
  }

  public onReconnect(handler: ReconnectHandler): () => void {
    this.reconnectListeners.add(handler);
    return () => this.reconnectListeners.delete(handler);
  }

  public getState(): WSConnectionState {
    return this.state;
  }

  public getLatencyMs(): number | null {
    return this.latencyMs;
  }

  public isMockMode(): boolean {
    return APP_CONFIG.demoMode && (this.manualMockMode || this.state === 'MOCK_STREAM');
  }
}

export const wsService = new CommandCenterWebSocket();
