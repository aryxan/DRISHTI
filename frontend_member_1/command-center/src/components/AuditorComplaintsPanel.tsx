import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  RefreshCw,
  Search,
  Send,
  ShieldAlert,
} from 'lucide-react';
import {
  fetchAllSecurityComplaints,
  updateSecurityComplaintStatus,
  type AdminComplaintRecord,
  type ComplaintStatus,
} from '../services/securityApi';

const STATUS_META: Record<string, { label: string; cls: string }> = {
  received: {
    label: 'Received',
    cls: 'bg-[#EFF6FF] border-[#BFDBFE] text-[#1D4ED8]',
  },
  under_progress: {
    label: 'Under Progress',
    cls: 'bg-[#FFFAEB] border-[#FEDF89] text-[#925000]',
  },
  details_requested: {
    label: 'Details Requested',
    cls: 'bg-[#FEF3F2] border-[#FECDCA] text-[#B42318]',
  },
  resolved: {
    label: 'Resolved',
    cls: 'bg-[#ECFDF3] border-[#ABEFC6] text-[#067647]',
  },
};

export const AuditorComplaintsPanel: React.FC<{ onToast: (msg: string) => void }> = ({
  onToast,
}) => {
  const [complaints, setComplaints] = useState<AdminComplaintRecord[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [draftStatus, setDraftStatus] = useState<Record<string, ComplaintStatus>>({});
  const [draftMessage, setDraftMessage] = useState<Record<string, string>>({});
  const [savingId, setSavingId] = useState<string | null>(null);

  const loadComplaints = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const rows = await fetchAllSecurityComplaints(statusFilter);
      setComplaints(rows);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load complaints.');
    } finally {
      setLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    void loadComplaints();
  }, [loadComplaints]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return complaints;
    return complaints.filter(
      (c) =>
        c.complaint_id.toLowerCase().includes(q) ||
        c.reporter_username.toLowerCase().includes(q) ||
        c.reporter_email.toLowerCase().includes(q) ||
        c.subject.toLowerCase().includes(q) ||
        c.category.toLowerCase().includes(q)
    );
  }, [complaints, search]);

  const handleUpdateStatus = async (c: AdminComplaintRecord) => {
    const nextStatus = draftStatus[c.complaint_id] ?? (c.status as ComplaintStatus);
    const note = (draftMessage[c.complaint_id] || '').trim();
    if (nextStatus === 'details_requested' && !note) {
      setError(`Please enter a message explaining what details are needed for ${c.complaint_id}.`);
      return;
    }
    setSavingId(c.complaint_id);
    setError(null);
    try {
      const updated = await updateSecurityComplaintStatus(c.complaint_id, nextStatus, note || null);
      setComplaints((prev) =>
        prev.map((item) => (item.complaint_id === updated.complaint_id ? updated : item))
      );
      setDraftMessage((prev) => ({ ...prev, [c.complaint_id]: '' }));
      onToast(
        `Updated ${updated.complaint_id} to ${STATUS_META[updated.status]?.label ?? updated.status}.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update complaint status.');
    } finally {
      setSavingId(null);
    }
  };

  return (
    <section className="space-y-4">
      <div className="bg-white border border-[#D9E2EC] rounded-[8px] p-4 shadow-2xs flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2.5 flex-1 min-w-[240px]">
          <div className="relative flex-1 max-w-sm">
            <Search className="w-4 h-4 text-[#465E73] absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search Complaint ID, reporter, or subject..."
              className="w-full h-9 rounded-[8px] border border-[#D9E2EC] pl-9 pr-3 text-[13px] text-[#172C41] focus:outline-none focus:border-[#175999]"
            />
          </div>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="h-9 rounded-[8px] border border-[#D9E2EC] px-3 text-[13px] bg-white text-[#172C41]"
          >
            <option value="all">All statuses</option>
            <option value="received">Received</option>
            <option value="under_progress">Under Progress</option>
            <option value="details_requested">Details Requested</option>
            <option value="resolved">Resolved</option>
          </select>
        </div>

        <button
          type="button"
          onClick={() => void loadComplaints()}
          className="h-9 px-3 rounded-[8px] border border-[#D9E2EC] bg-white hover:bg-[#F8FAFC] text-[13px] font-medium text-[#172C41] inline-flex items-center gap-1.5 cursor-pointer"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          Refresh
        </button>
      </div>

      {error && (
        <div className="p-3 rounded-[8px] bg-[#FEF3F2] border border-[#FECDCA] text-[#B42318] text-[13px] flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <div className="bg-white border border-[#D9E2EC] rounded-[8px] p-8 text-center text-[13px] text-[#465E73]">
          Loading complaints…
        </div>
      ) : filtered.length === 0 ? (
        <div className="bg-white border border-[#D9E2EC] rounded-[8px] p-10 text-center text-[13px] text-[#465E73] space-y-2">
          <ShieldAlert className="w-6 h-6 text-[#465E73] mx-auto" />
          <p>No complaints match your filter.</p>
        </div>
      ) : (
        <div className="space-y-4">
          {filtered.map((c) => {
            const meta = STATUS_META[c.status] ?? {
              label: c.status,
              cls: 'bg-slate-100 border-slate-300 text-slate-700',
            };
            const selectedStatus = draftStatus[c.complaint_id] ?? (c.status as ComplaintStatus);
            return (
              <div
                key={c.id}
                className="bg-white border border-[#D9E2EC] rounded-[8px] p-5 shadow-2xs space-y-3"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-[12px] font-bold text-[#175999] bg-[#EAF2FA] border border-[#BFDBFE] px-2 py-0.5 rounded">
                      {c.complaint_id}
                    </span>
                    <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full border text-[11px] font-semibold ${meta.cls}`}>
                      {meta.label}
                    </span>
                    <span className="text-[11px] font-mono uppercase px-2 py-0.5 rounded bg-[#F3F6FA] border border-[#D9E2EC] text-[#465E73]">
                      {c.severity}
                    </span>
                  </div>
                  <span className="text-[12px] text-[#465E73]">
                    Portal: <strong>{c.source_portal}</strong> · Reporter: <strong>@{c.reporter_username}</strong> ({c.reporter_email})
                  </span>
                </div>

                <div>
                  <h3 className="text-[15px] font-semibold text-[#172C41]">{c.subject}</h3>
                  <div className="text-[12px] text-[#465E73]">
                    Category: {c.category}
                    {c.reference_id ? ` · Ref: ${c.reference_id}` : ''}
                  </div>
                </div>

                <p className="text-[13px] text-[#334155] whitespace-pre-wrap bg-[#F8FAFC] border border-[#E2E8F0] rounded-[6px] p-3">
                  {c.description}
                </p>

                {c.updates.length > 0 && (
                  <div className="space-y-1.5 pt-1">
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-[#465E73]">
                      Status Timeline
                    </div>
                    <div className="space-y-1 max-h-36 overflow-y-auto pr-1">
                      {c.updates.map((u) => (
                        <div
                          key={u.id}
                          className="text-[12px] text-[#334155] flex flex-wrap items-baseline justify-between gap-2 bg-[#F8FAFC] px-2.5 py-1.5 rounded border border-[#E2E8F0]"
                        >
                          <span>
                            <strong className="text-[#172C41]">{u.actor_sub}</strong> ({STATUS_META[u.status]?.label ?? u.status}): {u.message}
                          </span>
                          <span className="text-[11px] text-[#64748B] font-mono">
                            {new Date(u.created_at).toLocaleString()}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                <div className="pt-3 border-t border-[#E2E8F0] grid grid-cols-1 md:grid-cols-12 gap-2.5 items-center">
                  <div className="md:col-span-3">
                    <select
                      value={selectedStatus}
                      onChange={(e) =>
                        setDraftStatus((prev) => ({
                          ...prev,
                          [c.complaint_id]: e.target.value as ComplaintStatus,
                        }))
                      }
                      className="w-full h-9 rounded-[8px] border border-[#D9E2EC] px-2.5 text-[13px] bg-white text-[#172C41]"
                    >
                      <option value="received">Received</option>
                      <option value="under_progress">Under Progress</option>
                      <option value="details_requested">Request Details</option>
                      <option value="resolved">Resolved</option>
                    </select>
                  </div>
                  <div className="md:col-span-6">
                    <input
                      type="text"
                      value={draftMessage[c.complaint_id] || ''}
                      onChange={(e) =>
                        setDraftMessage((prev) => ({
                          ...prev,
                          [c.complaint_id]: e.target.value,
                        }))
                      }
                      placeholder={
                        selectedStatus === 'details_requested'
                          ? 'Required: specify what details you need from the user...'
                          : 'Optional status message for the complainant...'
                      }
                      className="w-full h-9 rounded-[8px] border border-[#D9E2EC] px-3 text-[13px] text-[#172C41]"
                    />
                  </div>
                  <div className="md:col-span-3">
                    <button
                      type="button"
                      disabled={savingId === c.complaint_id}
                      onClick={() => void handleUpdateStatus(c)}
                      className="w-full h-9 rounded-[8px] bg-[#175999] hover:bg-[#104779] disabled:opacity-60 text-white text-[13px] font-medium inline-flex items-center justify-center gap-1.5 cursor-pointer"
                    >
                      {selectedStatus === 'resolved' ? (
                        <CheckCircle2 className="w-4 h-4" />
                      ) : (
                        <Send className="w-3.5 h-3.5" />
                      )}
                      {savingId === c.complaint_id ? 'Saving...' : 'Update Status'}
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
};
