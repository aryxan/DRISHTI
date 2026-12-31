import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Clock,
  HelpCircle,
  MessageSquarePlus,
  Send,
  ShieldAlert,
  X,
} from 'lucide-react';
import {
  createAdminComplaint,
  fetchMyComplaints,
  replyToAdminComplaint,
  type AdminComplaintRecord,
  type ComplaintSeverity,
  type MyComplaintsSummaryRecord,
} from '../services/securityApi';
import { useAuth } from '../context/AuthContext';

interface AdminComplaintPanelProps {
  sourcePortal: string;
  onClose?: () => void;
  onOpenAuth?: () => void;
  isModal?: boolean;
}

interface AdminComplaintModalProps {
  isOpen: boolean;
  onClose: () => void;
  sourcePortal: string;
}

const STATUS_BADGES: Record<string, { label: string; cls: string }> = {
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

export const AdminComplaintPanel: React.FC<AdminComplaintPanelProps> = ({
  sourcePortal,
  onClose,
  onOpenAuth,
  isModal = false,
}) => {
  const { isAuthenticated } = useAuth();
  const [view, setView] = useState<'new' | 'status'>('new');
  const [summary, setSummary] = useState<MyComplaintsSummaryRecord | null>(null);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const [category, setCategory] = useState('Access & Permissions');
  const [severity, setSeverity] = useState<ComplaintSeverity>('medium');
  const [subject, setSubject] = useState('');
  const [description, setDescription] = useState('');
  const [referenceId, setReferenceId] = useState('');

  const [replyDrafts, setReplyDrafts] = useState<Record<string, string>>({});
  const [replyingId, setReplyingId] = useState<string | null>(null);

  const loadMine = useCallback(async () => {
    if (!isAuthenticated) return;
    setLoading(true);
    setError(null);
    try {
      const data = await fetchMyComplaints();
      setSummary(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load complaints.');
    } finally {
      setLoading(false);
    }
  }, [isAuthenticated]);

  useEffect(() => {
    if (isAuthenticated) {
      void loadMine();
    }
  }, [isAuthenticated, loadMine]);

  const activeCount = summary?.active_count ?? 0;
  const maxActive = summary?.max_active ?? 3;
  const limitReached = activeCount >= maxActive;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (limitReached || submitting) return;
    setSubmitting(true);
    setError(null);
    setToast(null);
    try {
      const created = await createAdminComplaint({
        source_portal: sourcePortal,
        category,
        severity,
        subject,
        description,
        reference_id: referenceId.trim() || null,
      });
      setSubject('');
      setDescription('');
      setReferenceId('');
      setToast(`Complaint ${created.complaint_id} lodged (Status: Received).`);
      await loadMine();
      setView('status');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to lodge complaint.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleReply = async (c: AdminComplaintRecord) => {
    const msg = (replyDrafts[c.complaint_id] || '').trim();
    if (msg.length < 2 || replyingId) return;
    setReplyingId(c.complaint_id);
    setError(null);
    try {
      await replyToAdminComplaint(c.complaint_id, msg);
      setReplyDrafts((prev) => ({ ...prev, [c.complaint_id]: '' }));
      setToast(`Details sent for ${c.complaint_id}.`);
      await loadMine();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to send details.');
    } finally {
      setReplyingId(null);
    }
  };

  const card = (
    <div
      className={
        isModal
          ? 'w-full max-w-2xl max-h-[90vh] bg-white border border-[#D9E2EC] rounded-2xl shadow-xl flex flex-col overflow-hidden text-[#0F172A]'
          : 'w-full max-w-4xl mx-auto bg-white border border-[#D9E2EC] rounded-2xl shadow-xs flex flex-col overflow-hidden text-[#0F172A]'
      }
    >
      <div className="px-6 py-4 border-b border-[#E2E8F0] flex items-center justify-between gap-3 bg-[#F8FAFC]">
        <div className="flex items-center gap-2.5">
          <div className="w-9 h-9 rounded-lg bg-[#EFF6FF] border border-[#BFDBFE] flex items-center justify-center">
            <ShieldAlert className="w-4 h-4 text-[#1D4ED8]" />
          </div>
          <div>
            <h2 className="text-[16px] font-bold text-[#0F172A]">
              Complaint to Security Auditor
            </h2>
            <p className="text-[12px] text-[#475467]">
              Active complaints: <strong className="font-mono">{activeCount} / {maxActive}</strong>{' '}
              (max {maxActive} unresolved at a time)
            </p>
          </div>
        </div>
        {isModal && onClose && (
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="p-1.5 rounded-lg text-[#475467] hover:bg-[#E2E8F0]/60 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        )}
      </div>

      {!isAuthenticated ? (
        <div className="p-8 text-center space-y-3">
          <p className="text-[14px] text-[#475467]">
            Please sign in to lodge a complaint or track your active complaints with the Security Auditor.
          </p>
          {onOpenAuth && (
            <button
              type="button"
              onClick={onOpenAuth}
              className="h-9 px-4 rounded-lg bg-[#10365B] hover:bg-[#175999] text-white text-[13px] font-semibold cursor-pointer"
            >
              Sign In
            </button>
          )}
        </div>
      ) : (
        <>

        <div className="px-6 pt-3 border-b border-[#E2E8F0] flex items-center gap-2 bg-white">
          <button
            type="button"
            onClick={() => setView('new')}
            className={`px-3 py-2 text-[13px] font-medium border-b-2 transition-colors cursor-pointer inline-flex items-center gap-1.5 ${
              view === 'new'
                ? 'border-[#1D4ED8] text-[#1D4ED8]'
                : 'border-transparent text-[#475467] hover:text-[#0F172A]'
            }`}
          >
            <MessageSquarePlus className="w-3.5 h-3.5" />
            Lodge Complaint
          </button>
          <button
            type="button"
            onClick={() => setView('status')}
            className={`px-3 py-2 text-[13px] font-medium border-b-2 transition-colors cursor-pointer inline-flex items-center gap-1.5 ${
              view === 'status'
                ? 'border-[#1D4ED8] text-[#1D4ED8]'
                : 'border-transparent text-[#475467] hover:text-[#0F172A]'
            }`}
          >
            <Clock className="w-3.5 h-3.5" />
            Status ({summary?.complaints.length ?? 0})
          </button>
        </div>

        <div className="p-6 overflow-y-auto flex-1 space-y-4">
          {toast && (
            <div className="p-3 rounded-lg bg-[#ECFDF3] border border-[#ABEFC6] text-[#067647] text-[13px] flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>{toast}</span>
            </div>
          )}
          {error && (
            <div className="p-3 rounded-lg bg-[#FEF3F2] border border-[#FECDCA] text-[#B42318] text-[13px] flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {view === 'new' ? (
            <form onSubmit={handleSubmit} className="space-y-4">
              {limitReached && (
                <div className="p-3 rounded-lg bg-[#FFFAEB] border border-[#FEDF89] text-[#925000] text-[13px]">
                  You already have {maxActive} active complaints. Please wait until the Security Auditor resolves one before lodging a new complaint.
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-[12px] font-medium text-[#344054] mb-1">
                    Category
                  </label>
                  <select
                    value={category}
                    onChange={(e) => setCategory(e.target.value)}
                    disabled={limitReached}
                    className="w-full h-9 rounded-lg border border-[#D0D5DD] px-3 text-[13px] bg-white"
                  >
                    <option value="Access & Permissions">Access &amp; Permissions</option>
                    <option value="Security Concern">Security Concern</option>
                    <option value="AI / CV Issue">AI / CV False Positive or Error</option>
                    <option value="System Bug">System / Portal Bug</option>
                    <option value="Other">Other</option>
                  </select>
                </div>
                <div>
                  <label className="block text-[12px] font-medium text-[#344054] mb-1">
                    Priority
                  </label>
                  <select
                    value={severity}
                    onChange={(e) => setSeverity(e.target.value as ComplaintSeverity)}
                    disabled={limitReached}
                    className="w-full h-9 rounded-lg border border-[#D0D5DD] px-3 text-[13px] bg-white"
                  >
                    <option value="low">Low</option>
                    <option value="medium">Medium</option>
                    <option value="high">High</option>
                    <option value="critical">Critical</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="block text-[12px] font-medium text-[#344054] mb-1">
                  Subject
                </label>
                <input
                  type="text"
                  required
                  minLength={3}
                  disabled={limitReached}
                  value={subject}
                  onChange={(e) => setSubject(e.target.value)}
                  placeholder="Brief summary of the issue"
                  className="w-full h-9 rounded-lg border border-[#D0D5DD] px-3 text-[13px]"
                />
              </div>

              <div>
                <label className="block text-[12px] font-medium text-[#344054] mb-1">
                  Related Incident / Camera ID (optional)
                </label>
                <input
                  type="text"
                  disabled={limitReached}
                  value={referenceId}
                  onChange={(e) => setReferenceId(e.target.value)}
                  placeholder="e.g. cam-gate-01 or inc-1234"
                  className="w-full h-9 rounded-lg border border-[#D0D5DD] px-3 text-[13px]"
                />
              </div>

              <div>
                <label className="block text-[12px] font-medium text-[#344054] mb-1">
                  Description
                </label>
                <textarea
                  required
                  minLength={5}
                  rows={4}
                  disabled={limitReached}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Describe the issue clearly for the Security Auditor..."
                  className="w-full rounded-lg border border-[#D0D5DD] p-3 text-[13px]"
                />
              </div>

              <button
                type="submit"
                disabled={limitReached || submitting}
                className="w-full h-10 rounded-lg bg-[#1D4ED8] hover:bg-[#1E40AF] disabled:opacity-50 text-white text-[13px] font-semibold inline-flex items-center justify-center gap-2 cursor-pointer"
              >
                <Send className="w-4 h-4" />
                {submitting ? 'Submitting...' : 'Submit Complaint'}
              </button>
            </form>
          ) : loading && !summary ? (
            <p className="py-8 text-center text-[13px] text-[#475467]">Loading your complaints...</p>
          ) : !summary || summary.complaints.length === 0 ? (
            <div className="py-8 text-center text-[13px] text-[#475467] rounded-xl border border-dashed border-[#D0D5DD] bg-[#F8FAFC]">
              You have not lodged any complaints yet.
            </div>
          ) : (
            <div className="space-y-3">
              {summary.complaints.map((c) => {
                const badge = STATUS_BADGES[c.status] ?? {
                  label: c.status,
                  cls: 'bg-slate-100 border-slate-300 text-slate-700',
                };
                return (
                  <div
                    key={c.id}
                    className="rounded-xl border border-[#D9E2EC] bg-[#F8FAFC] p-4 space-y-2.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono text-[12px] font-bold text-[#1D4ED8] bg-[#EFF6FF] border border-[#BFDBFE] px-2 py-0.5 rounded">
                        {c.complaint_id}
                      </span>
                      <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full border text-[11px] font-semibold ${badge.cls}`}>
                        {badge.label}
                      </span>
                    </div>
                    <div className="text-[14px] font-semibold text-[#0F172A]">{c.subject}</div>
                    <div className="text-[12px] text-[#475467]">
                      {c.category} · Priority: <strong className="uppercase">{c.severity}</strong> · Portal: {c.source_portal}
                    </div>
                    <p className="text-[13px] text-[#334155] whitespace-pre-wrap">{c.description}</p>
                    {c.auditor_note && (
                      <div className="rounded-lg bg-white border border-[#E2E8F0] p-2.5 text-[12px] text-[#1E293B]">
                        <span className="font-semibold text-[#0F172A]">Security Auditor Note: </span>
                        {c.auditor_note}
                      </div>
                    )}
                    {c.status === 'details_requested' && (
                      <div className="pt-2 border-t border-[#E2E8F0] space-y-2">
                        <div className="flex items-center gap-1.5 text-[12px] font-semibold text-[#B42318]">
                          <HelpCircle className="w-3.5 h-3.5" />
                          Additional details requested — reply below:
                        </div>
                        <div className="flex gap-2">
                          <input
                            type="text"
                            value={replyDrafts[c.complaint_id] || ''}
                            onChange={(e) =>
                              setReplyDrafts((prev) => ({
                                ...prev,
                                [c.complaint_id]: e.target.value,
                              }))
                            }
                            placeholder="Provide the requested details..."
                            className="flex-1 h-9 rounded-lg border border-[#D0D5DD] bg-white px-3 text-[13px]"
                          />
                          <button
                            type="button"
                            disabled={replyingId === c.complaint_id || (replyDrafts[c.complaint_id] || '').trim().length < 2}
                            onClick={() => handleReply(c)}
                            className="h-9 px-3.5 rounded-lg bg-[#1D4ED8] hover:bg-[#1E40AF] disabled:opacity-50 text-white text-[12px] font-medium cursor-pointer"
                          >
                            {replyingId === c.complaint_id ? 'Sending...' : 'Send Details'}
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
        </>
      )}
    </div>
  );

  if (!isModal) return card;

  return (
    <div className="fixed inset-0 z-50 bg-slate-950/60 backdrop-blur-xs flex items-center justify-center p-4">
      {card}
    </div>
  );
};

export const AdminComplaintModal: React.FC<AdminComplaintModalProps> = ({
  isOpen,
  onClose,
  sourcePortal,
}) => {
  if (!isOpen) return null;
  return <AdminComplaintPanel sourcePortal={sourcePortal} onClose={onClose} isModal />;
};
