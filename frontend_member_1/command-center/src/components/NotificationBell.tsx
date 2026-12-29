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

function previewWords(
  text: string,
  maxWords = 7,
  maxChars = 56
): { preview: string; truncated: boolean } {
  const normalized = text.trim().replace(/\s+/g, ' ');
  const words = normalized.split(' ').filter(Boolean);
  let snippet = words.slice(0, maxWords).join(' ');
  let truncated = words.length > maxWords;

  if (snippet.length > maxChars) {
    snippet = snippet.slice(0, maxChars).trimEnd();
    truncated = true;
  }

  return {
    preview: truncated ? `${snippet}...` : normalized,
    truncated,
  };
}

export const NotificationBell: React.FC = () => {
  const { user, hasBearerToken } = useAuth();
  const isAdmin = user?.role === 'ADMIN';

  const [messages, setMessages] = useState<BroadcastMessageRecord[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [isOpen, setIsOpen] = useState(false);
  const [selectedMessage, setSelectedMessage] = useState<BroadcastMessageRecord | null>(null);
  const [flashMessage, setFlashMessage] = useState<BroadcastMessageRecord | null>(null);

  const containerRef = useRef<HTMLDivElement>(null);
  const seenIdsRef = useRef<Set<number>>(new Set());
  const initializedRef = useRef(false);

  const triggerFlash = useCallback((msg: BroadcastMessageRecord) => {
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
            setSelectedMessage((curr) => (curr?.id === data.id ? null : curr));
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

  useEffect(() => {
    if (!selectedMessage) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setSelectedMessage(null);
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [selectedMessage]);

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

  const handleOpenMessage = async (msg: BroadcastMessageRecord) => {
    setSelectedMessage(msg);
    setIsOpen(false);
    if (flashMessage?.id === msg.id) {
      setFlashMessage(null);
    }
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
      if (selectedMessage?.id === msg.id) setSelectedMessage(null);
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
                  const { preview, truncated } = previewWords(m.body, 7, 56);
                  return (
                    <div
                      key={m.id}
                      role="button"
                      tabIndex={0}
                      onClick={() => handleOpenMessage(m)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          handleOpenMessage(m);
                        }
                      }}
                      className={`w-full text-left px-4 py-3 hover:bg-[#F7F9FC] transition-colors cursor-pointer ${
                        !m.is_read ? 'bg-[#EFF6FF]/60' : 'bg-white'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="flex items-center gap-1.5 min-w-0">
                          {!m.is_read && (
                            <span className="w-2 h-2 rounded-full bg-[#175CD3] shrink-0" />
                          )}
                          <span className="text-[13px] font-semibold text-[#101828] truncate">
                            {m.title}
                          </span>
                        </div>
                        <div className="flex items-center gap-1.5 shrink-0">
                          <span
                            className={`px-1.5 py-0.5 rounded text-[10px] font-semibold uppercase ${
                              m.severity === 'critical'
                                ? 'bg-red-50 text-[#B42318] border border-red-200'
                                : m.severity === 'warning'
                                ? 'bg-amber-50 text-[#B54708] border border-amber-200'
                                : 'bg-[#EFF6FF] text-[#175CD3] border border-blue-200'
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
                              className="p-1 rounded text-[#667085] hover:text-[#B42318] hover:bg-red-50 cursor-pointer"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          )}
                        </div>
                      </div>
                      <p className="text-[12px] text-[#475467] mt-1 leading-relaxed line-clamp-2 break-words">
                        {preview}
                        {truncated && (
                          <span className="ml-1 text-[11px] text-[#175CD3] font-medium">
                            View message
                          </span>
                        )}
                      </p>
                      <div className="text-[11px] text-[#667085] mt-1.5 flex items-center justify-between">
                        <span className="truncate">
                          From {m.sender_sub} · {m.target_portal}
                        </span>
                        <span className="shrink-0 sa-tabular">
                          {new Date(m.created_at).toLocaleTimeString()}
                        </span>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        )}
      </div>

      {/* Real-time Flash Alert Toast (Subject + short preview, click to open dialog) */}
      {flashMessage && (
        <div
          role="alert"
          onClick={() => handleOpenMessage(flashMessage)}
          className={`fixed top-20 right-4 z-[90] max-w-sm w-full rounded-[12px] border p-4 shadow-lg cursor-pointer transition-all duration-150 ${
            flashMessage.severity === 'critical'
              ? 'bg-red-50 border-red-200 text-[#101828]'
              : flashMessage.severity === 'warning'
              ? 'bg-amber-50 border-amber-200 text-[#101828]'
              : 'bg-white border-[#E4E7EC] text-[#101828]'
          }`}
        >
          <div className="flex items-start gap-3">
            {flashMessage.severity === 'critical' ? (
              <ShieldAlert className="w-5 h-5 text-[#B42318] shrink-0 mt-0.5" />
            ) : flashMessage.severity === 'warning' ? (
              <AlertTriangle className="w-5 h-5 text-[#B54708] shrink-0 mt-0.5" />
            ) : (
              <Info className="w-5 h-5 text-[#175CD3] shrink-0 mt-0.5" />
            )}
            <div className="flex-1 min-w-0">
              <div className="text-[11px] font-medium text-[#667085] truncate">
                Security broadcast · {flashMessage.target_portal}
              </div>
              <div className="text-[13px] font-semibold text-[#101828] mt-0.5 truncate">
                {flashMessage.title}
              </div>
              <p className="text-[12px] text-[#475467] mt-1 leading-relaxed line-clamp-2 break-words">
                {previewWords(flashMessage.body, 7, 56).preview}
              </p>
              <div className="text-[11px] font-medium text-[#175CD3] mt-1">
                Click to read full message
              </div>
            </div>
            <button
              type="button"
              aria-label="Dismiss notification"
              onClick={(e) => {
                e.stopPropagation();
                setFlashMessage(null);
              }}
              className="p-1 rounded-[6px] text-[#667085] hover:text-[#101828] hover:bg-black/5 cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}

      {/* Full Notification Dialog Box */}
      {selectedMessage && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="notification-dialog-title"
          onClick={() => setSelectedMessage(null)}
          className="fixed inset-0 z-[100] bg-[#101828]/40 backdrop-blur-[2px] flex items-center justify-center p-4"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-full max-w-md bg-white border border-[#E4E7EC] rounded-[12px] shadow-xl overflow-hidden text-[#101828]"
          >
            <div className="px-5 py-4 bg-[#F7F9FC] border-b border-[#E4E7EC] flex items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="flex items-center gap-2 flex-wrap">
                  <span
                    className={`px-2 py-0.5 rounded-[6px] text-[10px] font-semibold uppercase ${
                      selectedMessage.severity === 'critical'
                        ? 'bg-red-50 text-[#B42318] border border-red-200'
                        : selectedMessage.severity === 'warning'
                        ? 'bg-amber-50 text-[#B54708] border border-amber-200'
                        : 'bg-[#EFF6FF] text-[#175CD3] border border-blue-200'
                    }`}
                  >
                    {selectedMessage.severity}
                  </span>
                  <span className="text-[11px] text-[#667085]">
                    {selectedMessage.target_portal}
                  </span>
                </div>
                <h3
                  id="notification-dialog-title"
                  className="text-[15px] font-semibold text-[#101828] mt-1.5 break-words"
                >
                  {selectedMessage.title}
                </h3>
              </div>
              <button
                type="button"
                aria-label="Close message dialog"
                onClick={() => setSelectedMessage(null)}
                className="p-1.5 rounded-[6px] text-[#667085] hover:text-[#101828] hover:bg-[#E4E7EC]/60 transition-colors cursor-pointer shrink-0"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="px-5 py-4 max-h-[55vh] overflow-y-auto">
              <p className="text-[13px] text-[#344054] leading-relaxed whitespace-pre-wrap break-words">
                {selectedMessage.body}
              </p>
            </div>

            <div className="px-5 py-3 bg-[#F7F9FC] border-t border-[#E4E7EC] flex items-center justify-between gap-3">
              <div className="text-[11px] text-[#667085] truncate">
                From {selectedMessage.sender_sub} ·{' '}
                <span className="sa-tabular">
                  {new Date(selectedMessage.created_at).toLocaleString()}
                </span>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                {isAdmin && (
                  <button
                    type="button"
                    onClick={(e) => handleDelete(e, selectedMessage)}
                    className="h-8 px-3 inline-flex items-center gap-1.5 rounded-[6px] border border-red-200 bg-white text-[12px] font-medium text-[#B42318] hover:bg-red-50 transition-colors cursor-pointer"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    Delete
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setSelectedMessage(null)}
                  className="h-8 px-3.5 inline-flex items-center rounded-[6px] bg-[#175CD3] hover:bg-[#1849A9] text-white text-[12px] font-medium transition-colors cursor-pointer"
                >
                  Close
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
};
