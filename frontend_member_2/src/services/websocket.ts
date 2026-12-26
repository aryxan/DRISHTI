import { APP_CONFIG, getAuthToken } from '../config/env';
import type { WebSocketMessage, WebSocketMessageType, WSConnectionState } from '../types/websocket';

type MessageHandler = (message: WebSocketMessage) => void;
type ConnectionStateListener = (state: WSConnectionState) => void;

const INITIAL_RECONNECT_MS = 2000;
const MAX_RECONNECT_MS = 30000;

export class IntelligenceWebSocketService {
  private socket: WebSocket | null = null;
  private messageListeners: Map<WebSocketMessageType | '*', Set<MessageHandler>> = new Map();
  private stateListeners: Set<ConnectionStateListener> = new Set();
  private state: WSConnectionState = 'CLOSED';
  private reconnectTimer: number | null = null;
  private isSimulated: boolean = APP_CONFIG.demoMode;
  private reconnectAttempts = 0;

  constructor(isSimulated: boolean = APP_CONFIG.demoMode) {
    this.isSimulated = isSimulated;
    if (isSimulated) {
      this.setState('SIMULATED');
    } else {
      this.connect();
    }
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

    // Support direct FastAPI /ws/alerts JSON payloads (e.g. incident_created / incident_updated / IncidentOut)
    const timestamp =
      typeof raw.timestamp === 'string' ? raw.timestamp : new Date().toISOString();

    if (raw.type === 'frame_update' && typeof raw.camera_id === 'string') {
      return {
        message_type: 'frame.update',
        timestamp,
        payload: raw,
      };
    }

    if (raw.type === 'ai_analysis_completed') {
      return {
        message_type: 'ai.analysis.completed',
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

  public setSimulatedMode(enabled: boolean): void {
    this.isSimulated = enabled;
    if (enabled) {
      this.disconnect();
      this.setState('SIMULATED');
    } else {
      this.reconnectAttempts = 0;
      this.connect();
    }
  }

  public isSimulatedMode(): boolean {
    return this.isSimulated;
  }

  public getState(): WSConnectionState {
    return this.state;
  }

  public connect(): void {
    if (this.isSimulated) {
      this.setState('SIMULATED');
      return;
    }

    if (
      this.socket &&
      (this.socket.readyState === WebSocket.OPEN || this.socket.readyState === WebSocket.CONNECTING)
    ) {
      return;
    }

    this.setState('CONNECTING');

    try {
      this.socket = new WebSocket(this.buildWsUrl());

      this.socket.onopen = () => {
        this.reconnectAttempts = 0;
        if (this.reconnectTimer) {
          window.clearTimeout(this.reconnectTimer);
          this.reconnectTimer = null;
        }
        this.setState('OPEN');
      };

      this.socket.onmessage = (event) => {
        try {
          const parsed = JSON.parse(event.data) as Record<string, unknown>;
          const normalized = this.normalizeIncomingMessage(parsed);
          this.dispatchMessage(normalized);
        } catch (e) {
          console.error('Failed to parse WebSocket message:', e);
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
    } catch (e) {
      console.error('WebSocket connection failed:', e);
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

  public disconnect(): void {
    if (this.reconnectTimer) {
      window.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.socket) {
      this.socket.close();
      this.socket = null;
    }
    this.setState(this.isSimulated ? 'SIMULATED' : 'CLOSED');
  }

  public onMessage(type: WebSocketMessageType | '*', handler: MessageHandler): () => void {
    if (!this.messageListeners.has(type)) {
      this.messageListeners.set(type, new Set());
    }
    this.messageListeners.get(type)!.add(handler);

    return () => {
      const set = this.messageListeners.get(type);
      if (set) {
        set.delete(handler);
      }
    };
  }

  public onStateChange(listener: ConnectionStateListener): () => void {
    this.stateListeners.add(listener);
    listener(this.state);
    return () => {
      this.stateListeners.delete(listener);
    };
  }

  /**
   * Helper to manually broadcast a normalized message
   */
  public dispatchMessage(message: WebSocketMessage): void {
    const specific = this.messageListeners.get(message.message_type);
    if (specific) {
      specific.forEach((fn) => fn(message));
    }
    const wildcard = this.messageListeners.get('*');
    if (wildcard) {
      wildcard.forEach((fn) => fn(message));
    }
  }

  private setState(newState: WSConnectionState): void {
    this.state = newState;
    this.stateListeners.forEach((fn) => fn(newState));
  }

  private scheduleReconnect(): void {
    if (this.isSimulated) return;
    if (!this.reconnectTimer) {
      const delay = Math.min(
        INITIAL_RECONNECT_MS * Math.pow(2, this.reconnectAttempts),
        MAX_RECONNECT_MS
      );
      this.reconnectAttempts += 1;
      this.reconnectTimer = window.setTimeout(() => {
        this.reconnectTimer = null;
        if (!this.isSimulated && this.state !== 'OPEN') {
          this.connect();
        }
      }, delay);
    }
  }
}

export const wsService = new IntelligenceWebSocketService(APP_CONFIG.demoMode);
