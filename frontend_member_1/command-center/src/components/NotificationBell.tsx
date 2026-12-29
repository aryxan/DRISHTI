import React, { useCallback, useEffect, useRef, useState } from 'react';
import { APP_CONFIG } from '../config/env';
import { useAuth } from '../context/AuthContext';
import {
  deleteBroadcastMessage,
  fetchMyMessages,
  markAllMessagesRead,
  markMessageRead,
  type BroadcastMessageRecord,
} from '../services/securityApi';
import { AlertTriangle, Bell, CheckCheck, Info, ShieldAlert, Trash2, X } from 'lucide-react';

function previewWords(text: string, maxWords = 7): { preview: string; truncated: boolean } {
  const words = text.trim().split(/\s+/).filter(Boolean);
  if (words.length <= maxWords) {
    return { preview: text.trim(), truncated: false };
  }
  return { preview: `${words.slice(0, maxWords).join(' ')}...`, truncated: true };
}

export const NotificationBell: React.FC = () => {
  const { user, hasBearerToken } = useAuth();
  const isAdmin = user?.role === 'ADMIN';

  const [messages, setMessages] = useState<BroadcastMessageRecord[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [isOpen, setIsOpen] = useState(false);
  const [expandedId, setExpandedId] = useState<number | null>(null);
  const [flashMessage, setFlashMessage] = useState<BroadcastMessageRecord | null>(null);
  const [flashExpanded, setFlashExpanded] = useState(false);

  const containerRef = useRef<HTMLDivElement>(null);
  const seenIdsRef = useRef<Set<number>>(new Set());
  const initializedRef = useRef(false);

  const triggerFlash = useCallback((msg: BroadcastMessageRecord) => {
    setFlashExpanded(false);
    setFlashMessage(msg);
    window.setTimeout(() => {
      setFlashMessage((curr) => (curr?.id === msg.id ? null : curr));
    }, 6500);
  }, []);

  const loadMessages = useCallback(async () => {
    if (!hasBearerToken || !user) return;
    try {
      const feed = await fetchMyMessages();
      setMessages(feed.messages);
      setUnreadCount(feed.unread_count);

      if (!initializedRef.current) {
        feed.messages.forEach((m) => seenIdsRef.current.add(m.id));
        initializedRef.current = true;
      } else {
        const newestUnread = feed.messages.find(
          (m) => !m.is_read && !seenIdsRef.current.has(m.id)
        );
        feed.messages.forEach((m) => seenIdsRef.current.add(m.id));
        if (newestUnread) {
          triggerFlash(newestUnread);
        }
      }
    } catch {
      // Ignore transient network errors
    }
  }, [hasBearerToken, user, triggerFlash]);

  useEffect(() => {
    loadMessages();
    if (!hasBearerToken || !user) return;
    const timer = window.setInterval(loadMessages, 15000);
    return () => window.clearInterval(timer);
  }, [loadMessages, hasBearerToken, user]);

  // Real-time WebSocket listener for new broadcasts and deletions
  useEffect(() => {
    if (!hasBearerToken || !user?.token) return;
    const wsUrl = `${APP_CONFIG.wsBaseUrl}?token=${encodeURIComponent(user.token)}`;
    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(wsUrl);
      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data) as {
            type?: string;
            id?: number;
            title?: string;
            body?: string;
            severity?: string;
            target_portal?: string;
            sender_sub?: string;
            sender_role?: string;
            created_at?: string;
          };
          if (data.type === 'security_broadcast_deleted' && data.id) {
            setMessages((prev) => {
              const removed = prev.find((m) => m.id === data.id);
              if (removed && !removed.is_read) {
                setUnreadCount((c) => Math.max(0, c - 1));
              }
              return prev.filter((m) => m.id !== data.id);
            });
            setFlashMessage((curr) => (curr?.id === data.id ? null : curr));
            return;
          }
          if (data.type === 'security_broadcast' && data.id) {
            const incoming: BroadcastMessageRecord = {
              id: data.id,
              title: data.title || 'Security Broadcast',
              body: data.body || '',
              severity: data.severity || 'info',
              target_portal: data.target_portal || 'all',
              sender_sub: data.sender_sub || 'security',
              sender_role: data.sender_role || 'admin',
              created_at: data.created_at || new Date().toISOString(),
              is_read: false,
            };
            const portalMatch =
              incoming.target_portal === 'all' ||
              user.role === 'ADMIN' ||
              (user.role === 'ANALYST' &&
                (incoming.target_portal === 'ai-portal' ||
                  incoming.target_portal === 'command-center')) ||
              ((user.role === 'OPERATOR' || user.role === 'VIEWER') &&
                incoming.target_portal === 'command-center');

            if (portalMatch && !seenIdsRef.current.has(incoming.id)) {
              seenIdsRef.current.add(incoming.id);
              setMessages((prev) => [incoming, ...prev]);
              setUnreadCount((prev) => prev + 1);
              triggerFlash(incoming);
            }
          }
        } catch {
          // Ignore non-JSON frames
        }
      };
    } catch {
      // Ignore WS init failures
    }
    return () => {
      ws?.close();
    };
  }, [hasBearerToken, user?.token, user?.role, triggerFlash]);

  useEffect(() => {
    const onOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setIsOpen(false);
      }
    };
    if (isOpen) document.addEventListener('mousedown', onOutside);
    return () => document.removeEventListener('mousedown', onOutside);
  }, [isOpen]);

  const handleMarkRead = async (msg: BroadcastMessageRecord) => {
    if (msg.is_read) return;
    try {
      await markMessageRead(msg.id);
      setMessages((prev) =>
        prev.map((m) => (m.id === msg.id ? { ...m, is_read: true } : m))
      );
      setUnreadCount((prev) => Math.max(0, prev - 1));
    } catch {
      // ignore
    }
  };

  const handleToggleItem = async (msg: BroadcastMessageRecord) => {
    setExpandedId((curr) => (curr === msg.id ? null : msg.id));
    await handleMarkRead(msg);
  };

  const handleDelete = async (e: React.MouseEvent, msg: BroadcastMessageRecord) => {
    e.stopPropagation();
    try {
      await deleteBroadcastMessage(msg.id);
      setMessages((prev) => prev.filter((m) => m.id !== msg.id));
      if (!msg.is_read) {
        setUnreadCount((prev) => Math.max(0, prev - 1));
      }
      if (expandedId === msg.id) setExpandedId(null);
      if (flashMessage?.id === msg.id) setFlashMessage(null);
    } catch {
      // ignore
    }
  };

  const handleMarkAllRead = async () => {
    try {
      await markAllMessagesRead();
      setMessages((prev) => prev.map((m) => ({ ...m, is_read: true })));
      setUnreadCount(0);
    } catch {
      // ignore
    }
  };

  if (!user) return null;

  return (
    <>
      <div className="relative" ref={containerRef}>
        <button
          type="button"
          onClick={() => setIsOpen((prev) => !prev)}
          title="Notifications"
          aria-label="Notifications"
          className="relative h-9 w-9 inline-flex items-center justify-center rounded-[8px] bg-white border border-[#E4E7EC] hover:bg-[#F7F9FC] text-[#475467] hover:text-[#101828] transition-colors duration-150 cursor-pointer"
        >
          <Bell className="w-4 h-4" />
          {unreadCount > 0 && (
            <span className="absolute -top-1 -right-1 min-w-[18px] h-[18px] px-1 rounded-full bg-[#175CD3] text-white text-[10px] font-semibold flex items-center justify-center shadow-2xs sa-tabular">
              {unreadCount > 99 ? '99+' : unreadCount}
            </span>
          )}
        </button>

        {isOpen && (
          <div className="absolute right-0 mt-2 w-80 sm:w-96 bg-white border border-[#E4E7EC] rounded-[10px] shadow-xl z-50 overflow-hidden text-[#101828]">
            <div className="px-4 py-3 bg-[#F7F9FC] border-b border-[#E4E7EC] flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Bell className="w-4 h-4 text-[#175CD3]" />
                <span className="text-[13px] font-semibold">
                  Notifications ({unreadCount} unread)
                </span>
              </div>
              {unreadCount > 0 && (
                <button
                  type="button"
                  onClick={handleMarkAllRead}
                  className="inline-flex items-center gap-1 text-[12px] font-medium text-[#175CD3] hover:underline cursor-pointer"
                >
                  <CheckCheck className="w-3.5 h-3.5" />
                  Mark all read
                </button>
              )}
            </div>

            <div className="max-h-80 overflow-y-auto divide-y divide-slate-100">
              {messages.length === 0 ? (
                <div className="py-8 px-4 text-center text-xs font-mono text-slate-400">
                  No security broadcast messages yet.
                </div>
              ) : (
                messages.map((m) => {
                  const isExpanded = expandedId === m.id;
                  const { preview, truncated } = previewWords(m.body, 7);
                  return (
                    <div
                      key={m.id}
                      role="button"
                      tabIndex={0}
                      onClick={() => handleToggleItem(m)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          handleToggleItem(m);
                        }
                      }}
                      className={`w-full text-left px-4 py-3 hover:bg-slate-50 transition-colors cursor-pointer ${
                        !m.is_read ? 'bg-blue-50/50' : 'bg-white'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="flex items-center gap-1.5 min-w-0">
                          {!m.is_read && (
                            <span className="w-2 h-2 rounded-full bg-[#1D4ED8] shrink-0" />
                          )}
                          <span className="text-xs font-bold text-[#0F172A] truncate">
                            {m.title}
                          </span>
                        </div>
                        <div className="flex items-center gap-1.5 shrink-0">
                          <span
                            className={`px-1.5 py-0.5 rounded text-[9px] font-mono font-bold uppercase ${
                              m.severity === 'critical'
                                ? 'bg-red-100 text-red-800'
                                : m.severity === 'warning'
                                ? 'bg-amber-100 text-amber-800'
                                : 'bg-blue-100 text-blue-800'
                            }`}
                          >
                            {m.severity}
                          </span>
                          {isAdmin && (
                            <button
                              type="button"
                              title="Delete notification"
                              aria-label={`Delete notification ${m.title}`}
                              onClick={(e) => handleDelete(e, m)}
                              className="p-1 rounded text-slate-400 hover:text-red-600 hover:bg-red-50 cursor-pointer"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          )}
                        </div>
                      </div>
                      <p className="text-xs text-slate-600 mt-1 leading-relaxed">
                        {isExpanded ? m.body : preview}
                        {!isExpanded && truncated && (
                          <span className="ml-1 text-[10px] font-mono text-[#1D4ED8] font-semibold">
                            Read more
                          </span>
                        )}
                      </p>
                      <div className="text-[10px] font-mono text-slate-400 mt-1.5 flex items-center justify-between">
                        <span>
                          From {m.sender_sub} · {m.target_portal}
                        </span>
                        <span>{new Date(m.created_at).toLocaleTimeString()}</span>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        )}
      </div>

      {/* Real-time Flash Alert Toast (Subject + short preview, click to expand full message) */}
      {flashMessage && (
        <div
          role="alert"
          onClick={() => {
            setFlashExpanded((prev) => !prev);
            handleMarkRead(flashMessage);
          }}
          className={`fixed top-20 right-4 z-[90] max-w-sm w-full rounded-2xl border p-4 shadow-2xl cursor-pointer animate-in fade-in slide-in-from-top-2 ${
            flashMessage.severity === 'critical'
              ? 'bg-red-50 border-red-300 text-red-950'
              : flashMessage.severity === 'warning'
              ? 'bg-amber-50 border-amber-300 text-amber-950'
              : 'bg-white border-[#1D4ED8]/40 text-[#0F172A]'
          }`}
        >
          <div className="flex items-start gap-3">
            {flashMessage.severity === 'critical' ? (
              <ShieldAlert className="w-5 h-5 text-red-600 shrink-0 mt-0.5" />
            ) : flashMessage.severity === 'warning' ? (
              <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
            ) : (
              <Info className="w-5 h-5 text-[#1D4ED8] shrink-0 mt-0.5" />
            )}
            <div className="flex-1 min-w-0">
              <div className="text-[10px] font-mono font-bold uppercase tracking-wider opacity-75">
                Live Security Broadcast · {flashMessage.target_portal}
              </div>
              <div className="text-sm font-bold mt-0.5">{flashMessage.title}</div>
              <p className="text-xs mt-1 leading-relaxed">
                {flashExpanded
                  ? flashMessage.body
                  : previewWords(flashMessage.body, 7).preview}
              </p>
              {!flashExpanded && previewWords(flashMessage.body, 7).truncated && (
                <div className="text-[10px] font-mono font-semibold text-[#1D4ED8] mt-1">
                  Click to view complete message
                </div>
              )}
            </div>
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                setFlashMessage(null);
              }}
              className="p-1 rounded-lg opacity-60 hover:opacity-100 cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}
    </>
  );
};
