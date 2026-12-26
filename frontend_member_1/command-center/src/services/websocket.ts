import { APP_CONFIG, getAuthToken } from '../config/env';
import type { WebSocketMessage, WSConnectionState } from '../types/websocket';

type MessageHandler = (msg: WebSocketMessage) => void;
type StateHandler = (state: WSConnectionState) => void;

const INITIAL_RECONNECT_MS = 2000;
const MAX_RECONNECT_MS = 30000;

export class CommandCenterWebSocket {
  private socket: WebSocket | null = null;
  private messageListeners: Set<MessageHandler> = new Set();
  private stateListeners: Set<StateHandler> = new Set();
  private reconnectTimer: number | null = null;
  private mockIntervalTimer: number | null = null;
  private state: WSConnectionState = 'CLOSED';
  private manualMockMode: boolean = APP_CONFIG.demoMode;
  private reconnectAttempts = 0;

  constructor() {
    this.connect();
  }

  private buildWsUrl(): string {
    const base = APP_CONFIG.wsBaseUrl;
    const token = getAuthToken();
    if (!token) return base;
    try {
      const url = new URL(base);
      url.searchParams.set('token', token);
      return url.toString();
    } catch {
      const sep = base.includes('?') ? '&' : '?';
      return `${base}${sep}token=${encodeURIComponent(token)}`;
    }
  }

  private normalizeIncomingMessage(raw: Record<string, unknown>): WebSocketMessage {
    if (typeof raw.message_type === 'string' && 'payload' in raw) {
      return raw as unknown as WebSocketMessage;
    }

    // Support direct FastAPI /ws/alerts JSON payloads (e.g. frame_update / CVEventIn / IncidentOut)
    const timestamp =
      typeof raw.timestamp === 'string' ? raw.timestamp : new Date().toISOString();

    if (raw.type === 'frame_update' && typeof raw.camera_id === 'string') {
      return {
        message_type: 'frame.update',
        timestamp,
        payload: raw,
      };
    }

    if (raw.type === 'incident_updated') {
      return {
        message_type: 'incident.updated',
        timestamp,
        payload: raw,
      };
    }

    if (raw.type === 'incident_created' || 'incident_id' in raw || ('id' in raw && 'event_type' in raw)) {
      return {
        message_type: 'incident.created',
        timestamp,
        payload: raw,
      };
    }

    if ('event_id' in raw && 'camera_id' in raw) {
      return {
        message_type: 'event.created',
        timestamp,
        payload: raw,
      };
    }

    if ('camera_id' in raw && ('stream_status' in raw || 'fps' in raw)) {
      return {
        message_type: 'camera.status',
        timestamp,
        payload: raw,
      };
    }

    return {
      message_type: 'system.alert',
      timestamp,
      payload: raw,
    };
  }

  public connect(): void {
    if (this.manualMockMode && APP_CONFIG.demoMode) {
      this.startMockStream();
      return;
    }

    if (this.socket && (this.socket.readyState === WebSocket.OPEN || this.socket.readyState === WebSocket.CONNECTING)) {
      return;
    }

    this.setState('CONNECTING');
    try {
      this.socket = new WebSocket(this.buildWsUrl());

      this.socket.onopen = () => {
        this.reconnectAttempts = 0;
        this.stopMockStream();
        this.setState('OPEN');
      };

      this.socket.onmessage = (event) => {
        try {
          const parsed = JSON.parse(event.data) as Record<string, unknown>;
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
        this.socket = null;
        this.setState('CLOSED');
        this.scheduleReconnect();
      };
    } catch {
      this.setState('CLOSED');
      this.scheduleReconnect();
    }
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
    // Demo simulation stream is strictly gated behind VITE_DEMO_MODE=true
    if (enabled && !APP_CONFIG.demoMode) {
      return;
    }
    this.manualMockMode = enabled;
    if (enabled) {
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
    if (this.reconnectTimer || (this.manualMockMode && APP_CONFIG.demoMode)) return;
    const delay = Math.min(
      INITIAL_RECONNECT_MS * Math.pow(2, this.reconnectAttempts),
      MAX_RECONNECT_MS
    );
    this.reconnectAttempts += 1;
    this.reconnectTimer = window.setTimeout(() => {
      this.reconnectTimer = null;
      if (!this.manualMockMode && this.state !== 'OPEN') {
        this.connect();
      }
    }, delay);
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

  private emitMessage(msg: WebSocketMessage): void {
    this.messageListeners.forEach((fn) => fn(msg));
  }

  public onMessage(handler: MessageHandler): () => void {
    this.messageListeners.add(handler);
    return () => this.messageListeners.delete(handler);
  }

  public onStateChange(handler: StateHandler): () => void {
    this.stateListeners.add(handler);
    handler(this.state);
    return () => this.stateListeners.delete(handler);
  }

  public getState(): WSConnectionState {
    return this.state;
  }

  public isMockMode(): boolean {
    return APP_CONFIG.demoMode && (this.manualMockMode || this.state === 'MOCK_STREAM');
  }
}

export const wsService = new CommandCenterWebSocket();
