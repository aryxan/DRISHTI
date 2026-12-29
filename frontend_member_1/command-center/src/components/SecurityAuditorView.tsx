import React, { useCallback, useEffect, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { DrishtiLoadingOverlay } from './DrishtiLoadingOverlay';
import {
  approveSecurityUser,
  blockSecurityUser,
  createSecurityUser,
  deleteBroadcastMessage,
  fetchAdminBroadcastMessages,
  fetchLoginAttempts,
  fetchSecurityAuditLogs,
  fetchSecuritySummary,
  fetchSecurityUsers,
  rejectSecurityUser,
  restoreSecurityUser,
  reviewLoginAttempt,
  revokeSecurityUser,
  sendBroadcastMessage,
  unlockSecurityUser,
  updateSecurityUserCredentials,
  type BroadcastMessageRecord,
  type BroadcastPortal,
  type BroadcastSeverity,
  type FalseNegativeStatus,
  type LoginAttemptRecord,
  type SecurityAuditLogRecord,
  type SecurityAuditSummary,
  type SecurityUserRecord,
} from '../services/securityApi';
import {
  AlertTriangle,
  CheckCircle2,
  KeyRound,
  Lock,
  Mail,
  Megaphone,
  Phone,
  RefreshCw,
  Send,
  ShieldAlert,
  ShieldCheck,
  ShieldOff,
  Trash2,
  UserCheck,
  UserPlus,
  UserX,
  X,
} from 'lucide-react';

export type AuditorSubTab = 'users' | 'pending' | 'attempts' | 'audit' | 'messages';

interface SecurityAuditorViewProps {
  onOpenAuth: () => void;
  activeTab?: AuditorSubTab;
  onTabChange?: (tab: AuditorSubTab) => void;
}

type BackendRole = 'admin' | 'operator' | 'analyst' | 'viewer';

function formatTimestamp(ts: string | null | undefined): string {
  if (!ts) return 'Never';
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return ts;
  return d.toLocaleString();
}

export const SecurityAuditorView: React.FC<SecurityAuditorViewProps> = ({
  onOpenAuth,
  activeTab,
  onTabChange,
}) => {
  const { user, hasBearerToken } = useAuth();
  const canReadAudit =
    hasBearerToken && (user?.role === 'ADMIN' || user?.role === 'ANALYST');
  const isAdmin = hasBearerToken && user?.role === 'ADMIN';

  const [internalSubTab, setInternalSubTab] = useState<AuditorSubTab>('users');
  const subTab = activeTab ?? internalSubTab;
  const setSubTab = (tab: AuditorSubTab) => {
    setInternalSubTab(tab);
    onTabChange?.(tab);
  };
  const [summary, setSummary] = useState<SecurityAuditSummary | null>(null);
  const [users, setUsers] = useState<SecurityUserRecord[]>([]);
  const [attempts, setAttempts] = useState<LoginAttemptRecord[]>([]);
  const [auditLogs, setAuditLogs] = useState<SecurityAuditLogRecord[]>([]);
  const [attemptFilter, setAttemptFilter] = useState<'all' | 'failed' | 'malicious'>('all');

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  // Add User Modal
  const [isAddOpen, setIsAddOpen] = useState(false);
  const [newUsername, setNewUsername] = useState('');
  const [newFullName, setNewFullName] = useState('');
  const [newEmail, setNewEmail] = useState('');
  const [newPhone, setNewPhone] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [newRole, setNewRole] = useState<BackendRole>('operator');

  // Edit Credentials Modal
  const [editUser, setEditUser] = useState<SecurityUserRecord | null>(null);
  const [editFullName, setEditFullName] = useState('');
  const [editEmail, setEditEmail] = useState('');
  const [editPhone, setEditPhone] = useState('');
  const [editRole, setEditRole] = useState<BackendRole>('operator');
  const [editPassword, setEditPassword] = useState('');

  // Revoke User Modal
  const [revokeTarget, setRevokeTarget] = useState<SecurityUserRecord | null>(null);
  const [revokeReason, setRevokeReason] = useState('');

  // Review Attempt Modal
  const [reviewTarget, setReviewTarget] = useState<LoginAttemptRecord | null>(null);
  const [reviewVerdict, setReviewVerdict] = useState<FalseNegativeStatus>('suspected');
  const [reviewMalicious, setReviewMalicious] = useState(false);
  const [reviewNotes, setReviewNotes] = useState('');

  const [submitting, setSubmitting] = useState(false);
  const [pendingRoles, setPendingRoles] = useState<Record<string, BackendRole>>({});
  const [showAllAuditLogs, setShowAllAuditLogs] = useState(false);

  const [broadcasts, setBroadcasts] = useState<BroadcastMessageRecord[]>([]);
  const [msgTitle, setMsgTitle] = useState('');
  const [msgBody, setMsgBody] = useState('');
  const [msgSeverity, setMsgSeverity] = useState<BroadcastSeverity>('info');
  const [msgPortal, setMsgPortal] = useState<BroadcastPortal>('all');

  const showToast = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast(null), 4000);
  };

  const loadAll = useCallback(async () => {
    if (!canReadAudit) return;
    setLoading(true);
    setError(null);
    try {
      const [sumData, usersData, attemptsData, logsData, msgsData] = await Promise.all([
        fetchSecuritySummary(),
        fetchSecurityUsers(),
        fetchLoginAttempts({
          outcome: attemptFilter === 'failed' ? 'failed' : undefined,
          maliciousOnly: attemptFilter === 'malicious',
          limit: 150,
        }),
        fetchSecurityAuditLogs(100),
        fetchAdminBroadcastMessages(),
      ]);
      setSummary(sumData);
      setUsers(usersData);
      setAttempts(attemptsData);
      setAuditLogs(logsData);
      setBroadcasts(msgsData);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load security audit data.');
    } finally {
      setLoading(false);
    }
  }, [canReadAudit, attemptFilter]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await createSecurityUser({
        username: newUsername,
        full_name: newFullName,
        email: newEmail,
        phone_number: newPhone,
        password: newPassword,
        role: newRole,
      });
      setIsAddOpen(false);
      setNewUsername('');
      setNewFullName('');
      setNewEmail('');
      setNewPhone('');
      setNewPassword('');
      setNewRole('operator');
      showToast('User registered in database.');
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to register user.');
    } finally {
      setSubmitting(false);
    }
  };

  const openEditModal = (u: SecurityUserRecord) => {
    setEditUser(u);
    setEditFullName(u.full_name);
    setEditEmail(u.email);
    setEditPhone(u.phone_number);
    setEditRole(u.role);
    setEditPassword('');
  };

  const handleUpdateCredentials = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editUser) return;
    setSubmitting(true);
    setError(null);
    try {
      await updateSecurityUserCredentials(editUser.id, {
        full_name: editFullName,
        email: editEmail,
        phone_number: editPhone,
        role: editRole,
        ...(editPassword.trim() ? { password: editPassword } : {}),
      });
      setEditUser(null);
      showToast(
        editPassword.trim()
          ? `Credentials updated for @${editUser.username} & auditor-initiated password change OTP sent.`
          : `Credentials updated for @${editUser.username}.`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update credentials.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleRevokeUser = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!revokeTarget) return;
    setSubmitting(true);
    setError(null);
    try {
      await revokeSecurityUser(revokeTarget.id, revokeReason);
      setRevokeTarget(null);
      setRevokeReason('');
      showToast(`Access revoked for @${revokeTarget.username}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to revoke user.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleRestoreUser = async (u: SecurityUserRecord) => {
    setSubmitting(true);
    setError(null);
    try {
      await restoreSecurityUser(u.id);
      showToast(`Access restored for @${u.username}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to restore user.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleApproveUser = async (u: SecurityUserRecord) => {
    setSubmitting(true);
    setError(null);
    const chosenRole = pendingRoles[u.id] ?? (u.role as BackendRole);
    try {
      const res = await approveSecurityUser(u.id, chosenRole);
      showToast(
        res.email_sent
          ? `Approved ${u.email} (${chosenRole.toUpperCase()}) and sent verification email.`
          : `Approved ${u.email} (${chosenRole.toUpperCase()}).`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to approve user.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleRejectUser = async (u: SecurityUserRecord) => {
    setSubmitting(true);
    setError(null);
    try {
      await rejectSecurityUser(u.id);
      showToast(`Rejected signup request for ${u.email}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reject user.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleUnlockUser = async (u: SecurityUserRecord) => {
    setSubmitting(true);
    setError(null);
    try {
      const res = await unlockSecurityUser(u.id);
      showToast(
        res.email_sent
          ? `Unlocked @${u.username} and sent email notification.`
          : `Unlocked @${u.username}.`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to unlock user.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleBlockUser = async (u: SecurityUserRecord) => {
    setSubmitting(true);
    setError(null);
    try {
      const res = await blockSecurityUser(u.id, 'Blocked by Security Auditor');
      showToast(
        res.email_sent
          ? `Blocked @${u.username} and sent email notification.`
          : `Blocked @${u.username}.`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to block user.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleSendBroadcast = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await sendBroadcastMessage({
        title: msgTitle,
        body: msgBody,
        severity: msgSeverity,
        target_portal: msgPortal,
      });
      setMsgTitle('');
      setMsgBody('');
      setMsgSeverity('info');
      setMsgPortal('all');
      showToast(`Broadcast message floated to ${msgPortal}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to send broadcast message.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleDeleteBroadcast = async (id: number) => {
    setSubmitting(true);
    setError(null);
    try {
      await deleteBroadcastMessage(id);
      setBroadcasts((prev) => prev.filter((b) => b.id !== id));
      showToast('Notification deleted.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete notification.');
    } finally {
      setSubmitting(false);
    }
  };

  const pendingUsers = users.filter((u) => u.approval_status === 'pending');

  const openReviewModal = (a: LoginAttemptRecord) => {
    setReviewTarget(a);
    setReviewVerdict(a.false_negative_status || 'suspected');
    setReviewMalicious(a.is_malicious);
    setReviewNotes(a.auditor_notes || '');
  };

  const handleReviewSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reviewTarget) return;
    setSubmitting(true);
    setError(null);
    try {
      await reviewLoginAttempt(reviewTarget.id, {
        false_negative_status: reviewVerdict,
        is_malicious: reviewMalicious,
        auditor_notes: reviewNotes,
      });
      setReviewTarget(null);
      showToast(`SOC verdict saved for attempt #${reviewTarget.id}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save SOC verdict.');
    } finally {
      setSubmitting(false);
    }
  };

  if (!canReadAudit) {
    return (
      <div className="bg-white border border-slate-200 rounded-2xl p-8 shadow-xs text-center max-w-2xl mx-auto my-8">
        <div className="w-12 h-12 rounded-xl bg-amber-100 border border-amber-200 flex items-center justify-center mx-auto mb-4">
          <ShieldAlert className="w-6 h-6 text-amber-700" />
        </div>
        <h2 className="text-lg font-bold text-[#0F172A] font-heading tracking-wide">
          Security Auditor Clearance Required
        </h2>
        <p className="text-xs text-slate-600 mt-2 max-w-md mx-auto leading-relaxed">
          You are currently signed in as <strong>{user?.username || 'guest'}</strong> (
          <span className="font-mono">{user?.role || 'NONE'}</span>). Sign in with an{' '}
          <span className="font-mono font-semibold">ADMIN</span> or{' '}
          <span className="font-mono font-semibold">ANALYST</span> account via Username +
          Password + 6-Digit OTP to access the SOC Security Auditor console.
        </p>
        <button
          type="button"
          onClick={onOpenAuth}
          className="mt-5 px-5 py-2.5 rounded-xl bg-[#1D4ED8] hover:bg-[#1E40AF] text-white text-xs font-mono font-bold uppercase tracking-wider cursor-pointer transition-colors"
        >
          Sign In as Security Auditor
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 bg-white border border-slate-200 rounded-2xl p-5 shadow-xs">
        <div>
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-5 h-5 text-[#1D4ED8]" />
            <h2 className="text-base md:text-lg font-bold text-[#0F172A] font-heading tracking-wider">
              SECURITY AUDITOR &amp; SOC CONSOLE
            </h2>
          </div>
          <p className="text-xs text-slate-500 mt-1">
            Monitor sign-in timestamps, manage mandatory user credentials, revoke access, and
            investigate failed/malicious login attempts &amp; false negatives.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={loadAll}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-slate-200 bg-[#F8FAFC] hover:bg-slate-100 text-xs font-mono font-semibold text-slate-700 cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
          {isAdmin && (
            <button
              type="button"
              onClick={() => setIsAddOpen(true)}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#C2410C] hover:bg-[#9A3412] text-white text-xs font-mono font-bold uppercase tracking-wider cursor-pointer shadow-xs"
            >
              <UserPlus className="w-3.5 h-3.5" />
              Add User
            </button>
          )}
        </div>
      </div>

      {toast && (
        <div className="px-4 py-2.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-mono flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{toast}</span>
        </div>
      )}

      {error && (
        <div className="px-4 py-2.5 rounded-xl bg-red-50 border border-red-200 text-red-700 text-xs font-mono flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* SOC KPI Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-xs">
          <div className="text-[11px] font-mono text-slate-500 uppercase">Registered Users</div>
          <div className="text-2xl font-bold text-[#0F172A] mt-1 font-mono">
            {summary?.total_users ?? users.length}
          </div>
          <div className="text-[11px] text-emerald-700 font-mono mt-1">
            {summary?.active_users ?? 0} Active
          </div>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-xs">
          <div className="text-[11px] font-mono text-slate-500 uppercase">Revoked Accounts</div>
          <div className="text-2xl font-bold text-red-700 mt-1 font-mono">
            {summary?.revoked_users ?? 0}
          </div>
          <div className="text-[11px] text-slate-500 font-mono mt-1">Access blocked</div>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-xs">
          <div className="text-[11px] font-mono text-slate-500 uppercase">
            Failed / Malicious Logins
          </div>
          <div className="text-2xl font-bold text-amber-700 mt-1 font-mono">
            {summary?.failed_attempts ?? 0}
          </div>
          <div className="text-[11px] text-red-600 font-mono mt-1">
            {summary?.malicious_attempts ?? 0} Flagged Malicious
          </div>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-xs">
          <div className="text-[11px] font-mono text-slate-500 uppercase">
            False Negatives (SOC)
          </div>
          <div className="text-2xl font-bold text-[#1D4ED8] mt-1 font-mono">
            {(summary?.suspected_false_negatives ?? 0) + (summary?.confirmed_false_negatives ?? 0)}
          </div>
          <div className="text-[11px] text-slate-500 font-mono mt-1">
            {summary?.suspected_false_negatives ?? 0} Suspected ·{' '}
            {summary?.confirmed_false_negatives ?? 0} Confirmed
          </div>
        </div>
      </div>

      {/* Sub-navigation */}
      <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 pb-3">
        {[
          { id: 'users', label: 'User & Credential Registry', icon: UserCheck },
          {
            id: 'pending',
            label: `Pending Requests${pendingUsers.length ? ` (${pendingUsers.length})` : ''}`,
            icon: UserPlus,
          },
          { id: 'attempts', label: 'Malicious & Failed Logins', icon: ShieldAlert },
          { id: 'audit', label: 'Audit Trail', icon: KeyRound },
          { id: 'messages', label: 'Messages', icon: Megaphone },
        ].map((item) => {
          const Icon = item.icon;
          const active = subTab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setSubTab(item.id as AuditorSubTab)}
              className={`inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-mono font-semibold transition-all cursor-pointer ${
                active
                  ? 'bg-[#1D4ED8] text-white shadow-xs'
                  : 'bg-white border border-slate-200 text-slate-700 hover:bg-slate-100'
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              {item.label}
            </button>
          );
        })}
      </div>

      {/* Tab 1: Users */}
      {subTab === 'users' && (
        <div className="space-y-4">
          <div className="bg-white border border-slate-200 rounded-2xl shadow-xs overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-[#F8FAFC] border-b border-slate-200 text-[11px] font-mono text-slate-500 uppercase">
                  <th className="py-3 px-4">User / Role</th>
                  <th className="py-3 px-4">Mandatory Contact</th>
                  <th className="py-3 px-4">Last Signed In</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4 text-right">Auditor Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-xs">
                {users.map((u) => (
                  <tr key={u.id} className="hover:bg-slate-50/70">
                    <td className="py-3 px-4">
                      <div className="font-semibold text-[#0F172A]">{u.full_name}</div>
                      <div className="font-mono text-[11px] text-slate-500 mt-0.5 flex items-center gap-1.5 flex-wrap">
                        <span>@{u.username}</span>
                        <span>·</span>
                        <span className="uppercase font-bold text-[#1D4ED8]">{u.role}</span>
                        <span
                          className={`px-1.5 py-0.5 rounded-full text-[9px] font-bold uppercase ${
                            u.availability_status === 'holiday'
                              ? 'bg-blue-100 text-blue-800'
                              : u.availability_status === 'away'
                              ? 'bg-amber-100 text-amber-800'
                              : 'bg-emerald-100 text-emerald-800'
                          }`}
                        >
                          {u.availability_status === 'holiday'
                            ? 'Holiday'
                            : u.availability_status === 'away'
                            ? 'Away'
                            : 'At Work'}
                        </span>
                      </div>
                    </td>
                    <td className="py-3 px-4 font-mono text-[11px] text-slate-700 space-y-0.5">
                      <div className="flex items-center gap-1.5">
                        <Mail className="w-3 h-3 text-slate-400" />
                        {u.email}
                      </div>
                      <div className="flex items-center gap-1.5">
                        <Phone className="w-3 h-3 text-slate-400" />
                        {u.phone_number}
                      </div>
                    </td>
                    <td className="py-3 px-4 font-mono text-[11px] text-slate-600">
                      <div>{formatTimestamp(u.last_signed_in_at)}</div>
                      {u.last_signed_in_ip && (
                        <div className="text-[10px] text-slate-400">IP: {u.last_signed_in_ip}</div>
                      )}
                    </td>
                    <td className="py-3 px-4">
                      {u.approval_status === 'pending' ? (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-amber-100 text-amber-800 border border-amber-200 font-mono text-[10px] font-bold">
                          PENDING APPROVAL
                        </span>
                      ) : u.approval_status === 'rejected' ? (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-red-100 text-red-800 border border-red-200 font-mono text-[10px] font-bold">
                          REJECTED
                        </span>
                      ) : u.is_locked ? (
                        <div>
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-red-100 text-red-800 border border-red-200 font-mono text-[10px] font-bold">
                            BLOCKED
                          </span>
                          {u.locked_reason && (
                            <div className="text-[10px] text-red-600 mt-1 max-w-[180px] truncate">
                              {u.locked_reason}
                            </div>
                          )}
                        </div>
                      ) : u.cooldown_until && new Date(u.cooldown_until).getTime() > Date.now() ? (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-amber-100 text-amber-800 border border-amber-200 font-mono text-[10px] font-bold">
                          15M COOLDOWN
                        </span>
                      ) : u.is_revoked ? (
                        <div>
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-red-100 text-red-800 border border-red-200 font-mono text-[10px] font-bold">
                            <ShieldOff className="w-3 h-3" />
                            REVOKED
                          </span>
                          {u.revoked_reason && (
                            <div className="text-[10px] text-red-600 mt-1 max-w-[180px] truncate">
                              {u.revoked_reason}
                            </div>
                          )}
                        </div>
                      ) : (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 border border-emerald-200 font-mono text-[10px] font-bold">
                          <CheckCircle2 className="w-3 h-3" />
                          ACTIVE
                        </span>
                      )}
                    </td>
                    <td className="py-3 px-4 text-right space-x-2 whitespace-nowrap">
                      {isAdmin ? (
                        <>
                          <button
                            type="button"
                            onClick={() => openEditModal(u)}
                            className="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-100 text-[11px] font-mono font-semibold text-slate-700 cursor-pointer"
                          >
                            Edit Credentials
                          </button>
                          {(u.is_locked ||
                            (u.cooldown_until &&
                              new Date(u.cooldown_until).getTime() > Date.now())) && (
                            <button
                              type="button"
                              disabled={submitting}
                              onClick={() => handleUnlockUser(u)}
                              className="px-2.5 py-1.5 rounded-lg bg-[#1D4ED8] hover:bg-[#1E40AF] text-white text-[11px] font-mono font-semibold cursor-pointer"
                            >
                              Unlock
                            </button>
                          )}
                          {!u.is_locked && !u.is_revoked && u.username !== user?.username && (
                            <button
                              type="button"
                              disabled={submitting}
                              onClick={() => handleBlockUser(u)}
                              className="px-2.5 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-700 text-white text-[11px] font-mono font-semibold cursor-pointer"
                            >
                              Block
                            </button>
                          )}
                          {u.is_revoked ? (
                            <button
                              type="button"
                              disabled={submitting}
                              onClick={() => handleRestoreUser(u)}
                              className="px-2.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-mono font-semibold cursor-pointer"
                            >
                              Restore
                            </button>
                          ) : (
                            <button
                              type="button"
                              disabled={u.username === user?.username}
                              onClick={() => setRevokeTarget(u)}
                              className="px-2.5 py-1.5 rounded-lg bg-red-600 hover:bg-red-700 disabled:opacity-40 text-white text-[11px] font-mono font-semibold cursor-pointer"
                            >
                              Revoke
                            </button>
                          )}
                        </>
                      ) : (
                        <span className="text-[11px] font-mono text-slate-400">Read-only</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          </div>
        </div>
      )}

      {/* Tab: Pending Requests */}
      {subTab === 'pending' && (
        <div className="bg-white border border-slate-200 rounded-2xl p-5 shadow-xs space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
            <div className="flex items-center gap-2">
              <UserPlus className="w-4 h-4 text-[#1D4ED8]" />
              <h3 className="text-sm font-bold font-heading text-[#0F172A] uppercase tracking-wider">
                Pending Signup Requests ({pendingUsers.length})
              </h3>
            </div>
            <span className="text-[11px] font-mono text-slate-500">
              Update role if needed, then approve to send verification email
            </span>
          </div>

          {pendingUsers.length === 0 ? (
            <div className="py-10 text-center text-xs font-mono text-slate-400">
              No pending signup requests at this time.
            </div>
          ) : (
            <div className="space-y-2.5">
              {pendingUsers.map((pu) => (
                <div
                  key={pu.id}
                  className="bg-[#F8FAFC] border border-slate-200 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3"
                >
                  <div className="text-xs">
                    <div className="font-semibold text-[#0F172A]">
                      {pu.full_name}{' '}
                      <span className="ml-1.5 px-2 py-0.5 rounded-full bg-blue-50 text-[#1D4ED8] border border-blue-200 font-mono text-[10px] uppercase">
                        Requested: {pu.role === 'analyst' ? 'AI Analyst' : 'Command Centre'}
                      </span>
                    </div>
                    <div className="font-mono text-[11px] text-slate-600 mt-1">
                      {pu.email}
                      {pu.phone_number ? ` · ${pu.phone_number}` : ''} · Requested{' '}
                      {formatTimestamp(pu.created_at)}
                    </div>
                  </div>
                  {isAdmin && (
                    <div className="flex items-center gap-2 flex-wrap">
                      <select
                        aria-label={`Assign role for ${pu.email}`}
                        value={pendingRoles[pu.id] ?? pu.role}
                        onChange={(e) =>
                          setPendingRoles((prev) => ({
                            ...prev,
                            [pu.id]: e.target.value as BackendRole,
                          }))
                        }
                        className="border border-slate-300 rounded-lg px-2.5 py-1.5 text-[11px] font-mono bg-white text-slate-800"
                      >
                        <option value="operator">Command Centre (Operator)</option>
                        <option value="analyst">AI Analyst</option>
                        <option value="viewer">Viewer</option>
                        <option value="admin">Security Auditor (Admin)</option>
                      </select>
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => handleApproveUser(pu)}
                        className="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-[11px] font-mono font-semibold cursor-pointer"
                      >
                        Approve &amp; Verify Email
                      </button>
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => handleRejectUser(pu)}
                        className="px-3 py-1.5 rounded-lg bg-red-600 hover:bg-red-700 disabled:opacity-50 text-white text-[11px] font-mono font-semibold cursor-pointer"
                      >
                        Reject
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Tab: Messages (Broadcast to All or Specific Portal) */}
      {subTab === 'messages' && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          <div className="lg:col-span-5 bg-white border border-slate-200 rounded-2xl p-5 shadow-xs">
            <div className="flex items-center gap-2 mb-3 pb-2 border-b border-slate-100">
              <Megaphone className="w-4 h-4 text-[#1D4ED8]" />
              <h3 className="text-sm font-bold font-heading text-[#0F172A] uppercase tracking-wider">
                Float Security Message
              </h3>
            </div>
            <form onSubmit={handleSendBroadcast} className="space-y-3">
              <div>
                <label className="block text-xs font-mono text-slate-600 mb-1">
                  Message Title *
                </label>
                <input
                  type="text"
                  required
                  minLength={2}
                  value={msgTitle}
                  onChange={(e) => setMsgTitle(e.target.value)}
                  placeholder="e.g. Scheduled Credential Rotation"
                  className="w-full border border-slate-300 rounded-xl px-3 py-2 text-xs font-mono"
                />
              </div>

              <div className="grid grid-cols-2 gap-2.5">
                <div>
                  <label className="block text-xs font-mono text-slate-600 mb-1">
                    Target Portal
                  </label>
                  <select
                    value={msgPortal}
                    onChange={(e) => setMsgPortal(e.target.value as BroadcastPortal)}
                    className="w-full border border-slate-300 rounded-xl px-3 py-2 text-xs font-mono bg-white"
                  >
                    <option value="all">All Portals</option>
                    <option value="command-center">Command Centre</option>
                    <option value="ai-portal">AI Portal</option>
                    <option value="security-auditor">Security Auditor</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-mono text-slate-600 mb-1">
                    Severity
                  </label>
                  <select
                    value={msgSeverity}
                    onChange={(e) => setMsgSeverity(e.target.value as BroadcastSeverity)}
                    className="w-full border border-slate-300 rounded-xl px-3 py-2 text-xs font-mono bg-white"
                  >
                    <option value="info">INFO</option>
                    <option value="warning">WARNING</option>
                    <option value="critical">CRITICAL</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="block text-xs font-mono text-slate-600 mb-1">
                  Message Body *
                </label>
                <textarea
                  required
                  minLength={2}
                  rows={4}
                  value={msgBody}
                  onChange={(e) => setMsgBody(e.target.value)}
                  placeholder="Write the message to flash immediately on target portals..."
                  className="w-full border border-slate-300 rounded-xl p-3 text-xs font-mono"
                />
              </div>

              <button
                type="submit"
                disabled={submitting}
                className="w-full py-2.5 rounded-xl bg-[#C2410C] hover:bg-[#9A3412] disabled:opacity-60 text-white text-xs font-mono font-bold uppercase tracking-wider flex items-center justify-center gap-2 cursor-pointer"
              >
                <Send className="w-3.5 h-3.5" />
                {submitting ? 'Floating...' : 'Float Message Now'}
              </button>
            </form>
          </div>

          <div className="lg:col-span-7 bg-white border border-slate-200 rounded-2xl p-5 shadow-xs">
            <h3 className="text-sm font-bold font-heading text-[#0F172A] uppercase tracking-wider mb-3 pb-2 border-b border-slate-100">
              Sent Broadcast History ({broadcasts.length})
            </h3>
            <div className="max-h-[380px] overflow-y-auto divide-y divide-slate-100">
              {broadcasts.length === 0 ? (
                <div className="py-10 text-center text-xs font-mono text-slate-400">
                  No messages floated yet.
                </div>
              ) : (
                broadcasts.map((b) => (
                  <div key={b.id} className="py-3 space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-bold text-[#0F172A]">{b.title}</span>
                      <div className="flex items-center gap-1.5">
                        <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 font-mono text-[10px]">
                          {b.target_portal}
                        </span>
                        <span
                          className={`px-2 py-0.5 rounded font-mono text-[10px] font-bold uppercase ${
                            b.severity === 'critical'
                              ? 'bg-red-100 text-red-800'
                              : b.severity === 'warning'
                              ? 'bg-amber-100 text-amber-800'
                              : 'bg-blue-100 text-blue-800'
                          }`}
                        >
                          {b.severity}
                        </span>
                        {isAdmin && (
                          <button
                            type="button"
                            disabled={submitting}
                            onClick={() => handleDeleteBroadcast(b.id)}
                            title="Delete notification"
                            className="p-1 rounded text-slate-400 hover:text-red-600 hover:bg-red-50 cursor-pointer"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </div>
                    </div>
                    <p className="text-xs text-slate-600">{b.body}</p>
                    <div className="text-[10px] font-mono text-slate-400">
                      Sent by {b.sender_sub} ({b.sender_role}) · {formatTimestamp(b.created_at)}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* Tab 2: Malicious & Failed Login Attempts */}
      {subTab === 'attempts' && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            {(
              [
                { id: 'all', label: 'All Login Events' },
                { id: 'failed', label: 'Failed Attempts' },
                { id: 'malicious', label: 'Malicious / Suspected FN' },
              ] as const
            ).map((f) => (
              <button
                key={f.id}
                type="button"
                onClick={() => setAttemptFilter(f.id)}
                className={`px-3 py-1.5 rounded-lg text-xs font-mono cursor-pointer ${
                  attemptFilter === f.id
                    ? 'bg-slate-900 text-white font-semibold'
                    : 'bg-white border border-slate-200 text-slate-600 hover:bg-slate-100'
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>

          <div className="bg-white border border-slate-200 rounded-2xl shadow-xs overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="bg-[#F8FAFC] border-b border-slate-200 text-[11px] font-mono text-slate-500 uppercase">
                    <th className="py-3 px-4">Timestamp</th>
                    <th className="py-3 px-4">Username / Stage</th>
                    <th className="py-3 px-4">Source IP</th>
                    <th className="py-3 px-4">Outcome &amp; Reason</th>
                    <th className="py-3 px-4">SOC / False Negative</th>
                    <th className="py-3 px-4 text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 text-xs">
                  {attempts.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="py-8 text-center text-slate-400 font-mono">
                        No login attempt records matching this filter.
                      </td>
                    </tr>
                  ) : (
                    attempts.map((a) => (
                      <tr key={a.id} className="hover:bg-slate-50/70">
                        <td className="py-3 px-4 font-mono text-[11px] text-slate-600 whitespace-nowrap">
                          {formatTimestamp(a.created_at)}
                        </td>
                        <td className="py-3 px-4">
                          <div className="font-mono font-semibold text-[#0F172A]">
                            @{a.username}
                          </div>
                          <div className="text-[10px] font-mono text-slate-500 uppercase">
                            stage: {a.stage}
                          </div>
                        </td>
                        <td className="py-3 px-4 font-mono text-[11px] text-slate-600">
                          {a.ip_address}
                        </td>
                        <td className="py-3 px-4">
                          <span
                            className={`inline-flex px-2 py-0.5 rounded-full font-mono text-[10px] font-bold uppercase ${
                              a.outcome === 'success'
                                ? 'bg-emerald-100 text-emerald-800'
                                : a.outcome === 'blocked'
                                ? 'bg-red-100 text-red-800'
                                : 'bg-amber-100 text-amber-800'
                            }`}
                          >
                            {a.outcome}
                          </span>
                          {a.failure_reason && (
                            <div className="text-[10px] font-mono text-red-600 mt-1">
                              {a.failure_reason}
                            </div>
                          )}
                        </td>
                        <td className="py-3 px-4 font-mono text-[11px]">
                          <div className="flex items-center gap-1.5 flex-wrap">
                            {a.is_malicious && (
                              <span className="px-1.5 py-0.5 rounded bg-red-600 text-white text-[10px] font-bold">
                                MALICIOUS
                              </span>
                            )}
                            <span className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-700 text-[10px] uppercase">
                              FN: {a.false_negative_status}
                            </span>
                          </div>
                          {a.auditor_notes && (
                            <div className="text-[10px] text-slate-500 mt-1 max-w-[200px] truncate">
                              {a.auditor_notes}
                            </div>
                          )}
                        </td>
                        <td className="py-3 px-4 text-right">
                          <button
                            type="button"
                            onClick={() => openReviewModal(a)}
                            className="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-100 text-[11px] font-mono font-semibold text-[#1D4ED8] cursor-pointer"
                          >
                            SOC Review
                          </button>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* Tab 3: Audit Trail */}
      {subTab === 'audit' && (
        <div className="bg-white border border-slate-200 rounded-2xl shadow-xs overflow-hidden">
          <div className={`overflow-x-auto ${showAllAuditLogs ? 'max-h-[360px] overflow-y-auto' : ''}`}>
            <table className="w-full text-left border-collapse">
              <thead className="sticky top-0 z-10">
                <tr className="bg-[#F8FAFC] border-b border-slate-200 text-[11px] font-mono text-slate-500 uppercase">
                  <th className="py-3 px-4">Timestamp</th>
                  <th className="py-3 px-4">Actor</th>
                  <th className="py-3 px-4">Action</th>
                  <th className="py-3 px-4">Target</th>
                  <th className="py-3 px-4">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-xs">
                {(showAllAuditLogs ? auditLogs : auditLogs.slice(0, 6)).map((log) => (
                  <tr key={log.id} className="hover:bg-slate-50/70">
                    <td className="py-3 px-4 font-mono text-[11px] text-slate-600 whitespace-nowrap">
                      {formatTimestamp(log.created_at)}
                    </td>
                    <td className="py-3 px-4 font-mono text-[11px]">
                      <span className="font-semibold text-[#0F172A]">{log.actor_sub}</span>{' '}
                      <span className="text-slate-400">({log.actor_role})</span>
                    </td>
                    <td className="py-3 px-4 font-mono text-[11px] font-semibold text-[#1D4ED8]">
                      {log.action}
                    </td>
                    <td className="py-3 px-4 font-mono text-[11px] text-slate-600">
                      {log.resource_type}:{log.resource_id}
                    </td>
                    <td className="py-3 px-4 font-mono text-[10px] text-slate-500 max-w-xs truncate">
                      {JSON.stringify(log.details_json)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {auditLogs.length > 6 && (
            <div className="px-4 py-3 bg-[#F8FAFC] border-t border-slate-200 flex items-center justify-between text-xs font-mono">
              <span className="text-slate-500">
                Showing {showAllAuditLogs ? auditLogs.length : 6} of {auditLogs.length} entries
              </span>
              <button
                type="button"
                onClick={() => setShowAllAuditLogs((prev) => !prev)}
                className="px-3 py-1.5 rounded-lg bg-white border border-slate-200 hover:bg-slate-100 font-semibold text-[#1D4ED8] cursor-pointer"
              >
                {showAllAuditLogs ? 'Show Top 6' : `Show More (${auditLogs.length - 6})`}
              </button>
            </div>
          )}
        </div>
      )}

      {/* Add User Modal */}
      {isAddOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/40 backdrop-blur-xs">
          <div className="bg-white border border-slate-200 rounded-2xl max-w-md w-full p-6 shadow-2xl relative">
            <button
              type="button"
              onClick={() => setIsAddOpen(false)}
              className="absolute top-4 right-4 p-1 rounded-lg text-slate-400 hover:text-slate-700 cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
            <h3 className="text-base font-bold font-heading text-[#0F172A] mb-1">
              Register Database User
            </h3>
            <p className="text-xs text-slate-500 mb-4">
              Name, email, phone number, username, and password are mandatory.
            </p>
            <form onSubmit={handleCreateUser} className="space-y-3">
              <input
                type="text"
                required
                placeholder="Full Name *"
                value={newFullName}
                onChange={(e) => setNewFullName(e.target.value)}
                className="w-full border border-slate-300 rounded-lg px-3 py-2 text-xs font-mono"
              />
              <input
                type="text"
                required
                placeholder="Username * (e.g. analyst01)"
                value={newUsername}
                onChange={(e) => setNewUsername(e.target.value)}
                className="w-full border border-slate-300 rounded-lg px-3 py-2 text-xs font-mono"
              />
              <input
                type="email"
                required
                placeholder="Mandatory Email *"
                value={newEmail}
                onChange={(e) => setNewEmail(e.target.value)}
                className="w-full border border-slate-300 rounded-lg px-3 py-2 text-xs font-mono"
              />
              <input
                type="tel"
                required
                placeholder="Mandatory Phone Number * (e.g. +91-9876543210)"
                value={newPhone}
                onChange={(e) => setNewPhone(e.target.value)}
                className="w-full border border-slate-300 rounded-lg px-3 py-2 text-xs font-mono"
              />
              <input
                type="password"
                required
                minLength={6}
                placeholder="Initial Password * (min 6 chars)"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                className="w-full border border-slate-300 rounded-lg px-3 py-2 text-xs font-mono"
              />
              <select
                value={newRole}
                onChange={(e) => setNewRole(e.target.value as BackendRole)}
                className="w-full border border-slate-300 rounded-lg px-3 py-2 text-xs font-mono bg-white"
              >
                <option value="operator">OPERATOR</option>
                <option value="analyst">ANALYST</option>
                <option value="admin">ADMIN (Security Auditor)</option>
                <option value="viewer">VIEWER</option>
              </select>
              <button
                type="submit"
                disabled={submitting}
                className="w-full py-2.5 rounded-xl bg-[#C2410C] hover:bg-[#9A3412] text-white text-xs font-mono font-bold uppercase cursor-pointer"
              >
                {submitting ? 'Saving...' : 'Create User Account'}
              </button>
            </form>
          </div>
        </div>
      )}

      {/* Edit Credentials Modal */}
      {editUser && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/40 backdrop-blur-xs">
          <div className="bg-white border border-slate-200 rounded-2xl max-w-md w-full p-6 shadow-2xl relative">
            <button
              type="button"
              onClick={() => setEditUser(null)}
              className="absolute top-4 right-4 p-1 rounded-lg text-slate-400 hover:text-slate-700 cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
            <h3 className="text-base font-bold font-heading text-[#0F172A] mb-1">
              Update Credentials: @{editUser.username}
            </h3>
            <p className="text-xs text-slate-500 mb-4">
              Modify registered profile or rotate password in the database.
            </p>
            <form onSubmit={handleUpdateCredentials} className="space-y-3">
              <input
                type="text"
                required
                placeholder="Full Name *"
                value={editFullName}
                onChange={(e) => setEditFullName(e.target.value)}
                className="w-full border border-slate-300 rounded-lg px-3 py-2 text-xs font-mono"
              />
              <input
                type="email"
                required
                placeholder="Email *"
                value={editEmail}
                onChange={(e) => setEditEmail(e.target.value)}
                className="w-full border border-slate-300 rounded-lg px-3 py-2 text-xs font-mono"
              />
              <input
                type="tel"
                required
                placeholder="Phone Number *"
                value={editPhone}
                onChange={(e) => setEditPhone(e.target.value)}
                className="w-full border border-slate-300 rounded-lg px-3 py-2 text-xs font-mono"
              />
              <select
                value={editRole}
                onChange={(e) => setEditRole(e.target.value as BackendRole)}
                className="w-full border border-slate-300 rounded-lg px-3 py-2 text-xs font-mono bg-white"
              >
                <option value="operator">OPERATOR</option>
                <option value="analyst">ANALYST</option>
                <option value="admin">ADMIN (Security Auditor)</option>
                <option value="viewer">VIEWER</option>
              </select>
              <div className="relative">
                <Lock className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="password"
                  minLength={6}
                  placeholder="New Password (leave blank to keep current)"
                  value={editPassword}
                  onChange={(e) => setEditPassword(e.target.value)}
                  className="w-full border border-slate-300 rounded-lg pl-9 pr-3 py-2 text-xs font-mono"
                />
              </div>
              <button
                type="submit"
                disabled={submitting}
                className="w-full py-2.5 rounded-xl bg-[#1D4ED8] hover:bg-[#1E40AF] text-white text-xs font-mono font-bold uppercase cursor-pointer"
              >
                {submitting ? 'Updating...' : 'Save Credential Changes'}
              </button>
            </form>
          </div>
        </div>
      )}

      {/* Revoke User Modal */}
      {revokeTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/40 backdrop-blur-xs">
          <div className="bg-white border border-slate-200 rounded-2xl max-w-md w-full p-6 shadow-2xl relative">
            <button
              type="button"
              onClick={() => setRevokeTarget(null)}
              className="absolute top-4 right-4 p-1 rounded-lg text-slate-400 hover:text-slate-700 cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
            <div className="flex items-center gap-2 text-red-700 mb-2">
              <UserX className="w-5 h-5" />
              <h3 className="text-base font-bold font-heading">
                Revoke Access: @{revokeTarget.username}
              </h3>
            </div>
            <p className="text-xs text-slate-600 mb-4">
              Revoking immediately blocks login and records a SOC audit entry.
            </p>
            <form onSubmit={handleRevokeUser} className="space-y-3">
              <textarea
                required
                minLength={3}
                rows={3}
                placeholder="Reason for revocation (e.g., Compromised credentials / Offboarded)"
                value={revokeReason}
                onChange={(e) => setRevokeReason(e.target.value)}
                className="w-full border border-slate-300 rounded-lg p-3 text-xs font-mono"
              />
              <button
                type="submit"
                disabled={submitting}
                className="w-full py-2.5 rounded-xl bg-red-600 hover:bg-red-700 text-white text-xs font-mono font-bold uppercase cursor-pointer"
              >
                {submitting ? 'Revoking...' : 'Confirm Revocation'}
              </button>
            </form>
          </div>
        </div>
      )}

      {/* SOC False-Negative Review Modal */}
      {reviewTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/40 backdrop-blur-xs">
          <div className="bg-white border border-slate-200 rounded-2xl max-w-md w-full p-6 shadow-2xl relative">
            <button
              type="button"
              onClick={() => setReviewTarget(null)}
              className="absolute top-4 right-4 p-1 rounded-lg text-slate-400 hover:text-slate-700 cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
            <h3 className="text-base font-bold font-heading text-[#0F172A] mb-1">
              SOC Review: Attempt #{reviewTarget.id} (@{reviewTarget.username})
            </h3>
            <p className="text-xs text-slate-500 mb-4">
              Classify false-negative status and malicious threat determination.
            </p>
            <form onSubmit={handleReviewSubmit} className="space-y-3">
              <select
                value={reviewVerdict}
                onChange={(e) => setReviewVerdict(e.target.value as FalseNegativeStatus)}
                className="w-full border border-slate-300 rounded-lg px-3 py-2 text-xs font-mono bg-white"
              >
                <option value="suspected">Suspected False Negative</option>
                <option value="confirmed_fn">Confirmed False Negative</option>
                <option value="confirmed_malicious">Confirmed Malicious</option>
                <option value="benign">Benign / False Positive</option>
                <option value="none">Unclassified (None)</option>
              </select>

              <label className="flex items-center gap-2 text-xs font-mono text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={reviewMalicious}
                  onChange={(e) => setReviewMalicious(e.target.checked)}
                />
                Flag as Malicious Attempt
              </label>

              <textarea
                rows={3}
                placeholder="SOC Auditor investigation notes..."
                value={reviewNotes}
                onChange={(e) => setReviewNotes(e.target.value)}
                className="w-full border border-slate-300 rounded-lg p-3 text-xs font-mono"
              />
              <button
                type="submit"
                disabled={submitting}
                className="w-full py-2.5 rounded-xl bg-[#1D4ED8] hover:bg-[#1E40AF] text-white text-xs font-mono font-bold uppercase cursor-pointer"
              >
                {submitting ? 'Saving...' : 'Save SOC Verdict'}
              </button>
            </form>
          </div>
        </div>
      )}
      <DrishtiLoadingOverlay
        visible={(loading && users.length === 0) || submitting}
        label="Syncing Security Auditor..."
      />
    </div>
  );
};
