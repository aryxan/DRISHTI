import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { getAllowedDashboards, PORTAL_CATALOG, type DashboardPortal } from '../types/auth';
import { DrishtiLoadingOverlay } from './DrishtiLoadingOverlay';
import { WorkStatusBadge } from './WorkStatusBadge';
import {
  approveSecurityUser,
  blockSecurityUser,
  createSecurityUser,
  deleteBroadcastMessage,
  fetchAdminBroadcastMessages,
  fetchDirectEmailReplies,
  fetchLoginAttempts,
  fetchSecurityAuditLogs,
  fetchSecurityEmailUsage,
  fetchSecuritySummary,
  fetchSecurityUsers,
  rejectSecurityUser,
  restoreSecurityUser,
  reviewLoginAttempt,
  revokeSecurityUser,
  sendBroadcastMessage,
  sendSecurityEmail,
  unlockSecurityUser,
  requestPasswordChangeOtp,
  updateSecurityUserCredentials,
  type BroadcastMessageRecord,
  type BroadcastPortal,
  type BroadcastSeverity,
  type DirectEmailReplyRecord,
  type FalseNegativeStatus,
  type LoginAttemptRecord,
  type SecurityAuditLogRecord,
  type SecurityAuditSummary,
  type SecurityEmailUsageRecord,
  type SecurityUserRecord,
} from '../services/securityApi';
import {
  AlertTriangle,
  CheckCircle2,
  Lock,
  Mail,
  MoreVertical,
  Phone,
  RefreshCw,
  Search,
  Send,
  ShieldAlert,
  ShieldOff,
  Trash2,
  UserPlus,
  Users,
  X,
} from 'lucide-react';

export type AuditorSubTab = 'users' | 'pending' | 'attempts' | 'audit' | 'messages' | 'email';

interface SecurityAuditorViewProps {
  onOpenAuth: () => void;
  activeTab?: AuditorSubTab;
  onTabChange?: (tab: AuditorSubTab) => void;
  onPendingCountChange?: (count: number) => void;
}

type BackendRole = 'admin' | 'operator' | 'analyst' | 'viewer';

function formatDateTime(ts: string | null | undefined): string {
  if (!ts) return 'Never signed in';
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return ts;
  return d.toLocaleString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
}

function pluralize(count: number, singular: string, plural?: string): string {
  return count === 1 ? singular : plural || `${singular}s`;
}

function roleDisplayLabel(role: string): string {
  switch (role.toLowerCase()) {
    case 'admin':
      return 'Security Auditor';
    case 'operator':
      return 'Operator';
    case 'analyst':
      return 'Analyst';
    case 'viewer':
      return 'Viewer';
    default:
      return role;
  }
}

function getUserInitials(fullName: string, username: string): string {
  const parts = (fullName || username).trim().split(/\s+/).filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }
  return (parts[0] || 'U').slice(0, 2).toUpperCase();
}

function getAccountStatusKey(u: SecurityUserRecord): string {
  if (u.approval_status === 'pending') return 'pending';
  if (u.approval_status === 'rejected') return 'rejected';
  if (u.is_locked) return 'blocked';
  if (u.cooldown_until && new Date(u.cooldown_until).getTime() > Date.now()) return 'cooldown';
  if (u.is_revoked) return 'revoked';
  return 'active';
}

const SECTION_HEADERS: Record<AuditorSubTab, { title: string; subtitle: string }> = {
  users: {
    title: 'Security overview',
    subtitle: 'Manage user access, review sign-in activity and investigate security events.',
  },
  pending: {
    title: 'Access requests',
    subtitle: 'Review pending sign-up requests, assign appropriate roles and approve account access.',
  },
  attempts: {
    title: 'Login activity',
    subtitle: 'Monitor failed, blocked and suspicious authentication attempts across DRISHTI.',
  },
  audit: {
    title: 'Audit logs',
    subtitle: 'Inspect authentication and user-access events recorded by the security service.',
  },
  messages: {
    title: 'Broadcast messages',
    subtitle: 'Send security announcements to all portals or target specific operational teams.',
  },
  email: {
    title: 'Direct email & replies',
    subtitle: 'Send unboxed emails via Google Mail macro, monitor the 100/day quota, and review replies to custom emails.',
  },
};

export const SecurityAuditorView: React.FC<SecurityAuditorViewProps> = ({
  onOpenAuth,
  activeTab,
  onPendingCountChange,
}) => {
  const { user, hasBearerToken, logout } = useAuth();
  const hasAuditorPortalAccess = getAllowedDashboards(user).includes('security-auditor');
  const canReadAudit =
    hasBearerToken &&
    (user?.role === 'ADMIN' || user?.role === 'ANALYST' || hasAuditorPortalAccess);
  const isAdmin = hasBearerToken && (user?.role === 'ADMIN' || hasAuditorPortalAccess);

  const subTab: AuditorSubTab = activeTab ?? 'users';
  const [summary, setSummary] = useState<SecurityAuditSummary | null>(null);
  const [users, setUsers] = useState<SecurityUserRecord[]>([]);
  const [attempts, setAttempts] = useState<LoginAttemptRecord[]>([]);
  const [auditLogs, setAuditLogs] = useState<SecurityAuditLogRecord[]>([]);
  const [broadcasts, setBroadcasts] = useState<BroadcastMessageRecord[]>([]);

  // User Management filters
  const [userSearch, setUserSearch] = useState('');
  const [roleFilter, setRoleFilter] = useState<string>('all');
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [openMenuUserId, setOpenMenuUserId] = useState<string | null>(null);
  const menuContainerRef = useRef<HTMLDivElement>(null);

  // Login Activity filter
  const [attemptFilter, setAttemptFilter] = useState<'all' | 'failed' | 'malicious'>('all');

  // Audit logs expansion
  const [showAllAuditLogs, setShowAllAuditLogs] = useState(false);

  // Loading & feedback
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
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
  const [newDashboards, setNewDashboards] = useState<DashboardPortal[]>(['command-center']);

  // Edit Credentials Modal
  const [editUser, setEditUser] = useState<SecurityUserRecord | null>(null);
  const [editFullName, setEditFullName] = useState('');
  const [editEmail, setEditEmail] = useState('');
  const [editPhone, setEditPhone] = useState('');
  const [editRole, setEditRole] = useState<BackendRole>('operator');
  const [editDashboards, setEditDashboards] = useState<DashboardPortal[]>(['command-center']);
  const [passwordChallenge, setPasswordChallenge] = useState('');
  const [passwordCode, setPasswordCode] = useState('');
  const [passwordHint, setPasswordHint] = useState('');
  const [editPassword, setEditPassword] = useState('');

  // Revoke / Block Confirmation Modals
  const [revokeTarget, setRevokeTarget] = useState<SecurityUserRecord | null>(null);
  const [revokeReason, setRevokeReason] = useState('');
  const [blockTarget, setBlockTarget] = useState<SecurityUserRecord | null>(null);
  const [blockReason, setBlockReason] = useState('');

  // Review Attempt Modal
  const [reviewTarget, setReviewTarget] = useState<LoginAttemptRecord | null>(null);
  const [reviewVerdict, setReviewVerdict] = useState<FalseNegativeStatus>('suspected');
  const [reviewMalicious, setReviewMalicious] = useState(false);
  const [reviewNotes, setReviewNotes] = useState('');

  // Pending Approvals role selection
  const [pendingRoles, setPendingRoles] = useState<Record<string, BackendRole>>({});

  // Broadcast Messages composer
  const [msgTitle, setMsgTitle] = useState('');
  const [msgBody, setMsgBody] = useState('');
  const [msgSeverity, setMsgSeverity] = useState<BroadcastSeverity>('info');
  const [msgPortal, setMsgPortal] = useState<BroadcastPortal>('all');

  // Direct Email Dispatch (Google Macro)
  const [emailMode, setEmailMode] = useState<'all' | 'user'>('all');
  const [emailTargetUserId, setEmailTargetUserId] = useState('');
  const [emailSubject, setEmailSubject] = useState('');
  const [emailBody, setEmailBody] = useState('');
  const [emailSeverity, setEmailSeverity] = useState<BroadcastSeverity>('info');
  const [sendingEmail, setSendingEmail] = useState(false);
  const [emailUsage, setEmailUsage] = useState<SecurityEmailUsageRecord | null>(null);
  const [emailReplies, setEmailReplies] = useState<DirectEmailReplyRecord[]>([]);

  const showToast = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast(null), 4500);
  };

  useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (menuContainerRef.current && !menuContainerRef.current.contains(e.target as Node)) {
        setOpenMenuUserId(null);
      }
    };
    if (openMenuUserId) {
      document.addEventListener('mousedown', handleOutside);
    }
    return () => document.removeEventListener('mousedown', handleOutside);
  }, [openMenuUserId]);

  const [revision, setRevision] = useState(0);
  const [loadingTab, setLoadingTab] = useState(false);
  const refresh = () => setRevision(value => value + 1);

  // The user list drives both the main table and pending badge. Render it
  // immediately, even when aggregation over the sign-in history takes longer.
  useEffect(() => {
    if (!canReadAudit) return;
    const controller = new AbortController();
    const { signal } = controller;
    setLoading(true);
    setError(null);
    const report = (err: unknown) => {
      if (!signal.aborted) setError(err instanceof Error ? err.message : 'Failed to load overview.');
    };
    void fetchSecurityUsers(signal)
      .then(rows => { if (!signal.aborted) setUsers(rows); })
      .catch(report)
      .finally(() => { if (!signal.aborted) setLoading(false); });
    void fetchSecuritySummary(signal)
      .then(data => { if (!signal.aborted) setSummary(data); })
      .catch(report);
    return () => controller.abort();
  }, [canReadAudit, revision]);

  useEffect(() => {
    if (!canReadAudit || subTab === 'users' || subTab === 'pending') {
      setLoadingTab(false);
      return;
    }
    const controller = new AbortController();
    const { signal } = controller;
    setLoadingTab(true);
    setError(null);
    const loadTab = async () => {
      if (subTab === 'attempts') {
        const rows = await fetchLoginAttempts({
          outcome: attemptFilter === 'failed' ? 'failed' : undefined,
          maliciousOnly: attemptFilter === 'malicious',
          limit: 150,
          signal,
        });
        if (!signal.aborted) setAttempts(rows);
      } else if (subTab === 'audit') {
        const rows = await fetchSecurityAuditLogs(100, signal);
        if (!signal.aborted) setAuditLogs(rows);
      } else if (subTab === 'messages') {
        const rows = await fetchAdminBroadcastMessages(signal);
        if (!signal.aborted) setBroadcasts(rows);
      } else if (subTab === 'email') {
        const [usage, replies] = await Promise.all([
          fetchSecurityEmailUsage(signal).catch(() => null),
          fetchDirectEmailReplies(100, signal).catch(() => [] as DirectEmailReplyRecord[]),
        ]);
        if (!signal.aborted) {
          if (usage) setEmailUsage(usage);
          setEmailReplies(replies);
        }
      }
    };
    void loadTab()
      .catch(err => {
        if (signal.aborted) return;
        if (subTab === 'attempts') setAttempts([]);
        if (subTab === 'audit') setAuditLogs([]);
        if (subTab === 'messages') setBroadcasts([]);
        setError(err instanceof Error ? err.message : 'Failed to load tab.');
      })
      .finally(() => { if (!signal.aborted) setLoadingTab(false); });
    return () => controller.abort();
  }, [canReadAudit, subTab, attemptFilter, revision]);

  const pendingUsers = useMemo(
    () => users.filter((u) => u.approval_status === 'pending'),
    [users]
  );

  useEffect(() => {
    onPendingCountChange?.(pendingUsers.length);
  }, [pendingUsers.length, onPendingCountChange]);

  const filteredUsers = useMemo(() => {
    const q = userSearch.trim().toLowerCase();
    return users.filter((u) => {
      if (roleFilter !== 'all' && u.role !== roleFilter) return false;
      if (statusFilter !== 'all' && getAccountStatusKey(u) !== statusFilter) return false;
      if (!q) return true;
      return (
        u.full_name.toLowerCase().includes(q) ||
        u.username.toLowerCase().includes(q) ||
        u.email.toLowerCase().includes(q) ||
        (u.phone_number && u.phone_number.toLowerCase().includes(q))
      );
    });
  }, [users, userSearch, roleFilter, statusFilter]);

  const hasActiveUserFilters =
    userSearch.trim() !== '' || roleFilter !== 'all' || statusFilter !== 'all';

  const clearUserFilters = () => {
    setUserSearch('');
    setRoleFilter('all');
    setStatusFilter('all');
  };

  const toggleDashboardOption = (
    current: DashboardPortal[],
    portal: DashboardPortal
  ): DashboardPortal[] => {
    if (current.includes(portal)) {
      if (current.length <= 1) return current;
      return current.filter((item) => item !== portal);
    }
    return [...current, portal];
  };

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
        allowed_dashboards: newDashboards,
      });
      setIsAddOpen(false);
      setNewUsername('');
      setNewFullName('');
      setNewEmail('');
      setNewPhone('');
      setNewPassword('');
      setNewRole('operator');
      setNewDashboards(['command-center']);
      showToast('User account created.');
      refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to create user.');
    } finally {
      setSubmitting(false);
    }
  };

  const openEditModal = (u: SecurityUserRecord) => {
    setOpenMenuUserId(null);
    setError(null);
    setEditUser(u);
    setEditFullName(u.full_name);
    setEditEmail(u.email);
    setEditPhone(u.phone_number);
    setEditRole(u.role);
    setEditDashboards(
      u.allowed_dashboards && u.allowed_dashboards.length > 0
        ? u.allowed_dashboards
        : u.role === 'admin'
          ? ['security-auditor']
          : ['command-center']
    );
    setEditPassword('');
    setPasswordChallenge('');
    setPasswordCode('');
    setPasswordHint('');
  };

  const handleUpdateCredentials = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editUser) return;
    setSubmitting(true);
    setError(null);
    try {
      if (editPassword && editEmail.trim().toLowerCase() !== editUser.email) {
        setError('Change the password and email separately.');
        return;
      }
      if (editPassword && !passwordChallenge) {
        const result = await requestPasswordChangeOtp(editUser.id);
        setPasswordChallenge(result.challenge_id || '');
        setPasswordHint(result.dev_otp ? `Development code ${result.dev_otp}` : `Code sent to ${result.delivery_target}`);
        return;
      }
      await updateSecurityUserCredentials(editUser.id, {
        full_name: editFullName,
        email: editEmail,
        phone_number: editPhone,
        role: editRole,
        allowed_dashboards: editDashboards,
        ...(editPassword ? {
          password: editPassword, challenge_id: passwordChallenge, otp_code: passwordCode,
        } : {}),
      });
      setEditUser(null);
      if (editUser.id === user?.user_id && (editPassword || editEmail !== editUser.email)) {
        logout();
        return;
      }
      showToast(`Credentials updated for @${editUser.username}.`);
      refresh();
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
      refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to revoke user.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleBlockUser = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!blockTarget) return;
    setSubmitting(true);
    setError(null);
    try {
      const res = await blockSecurityUser(
        blockTarget.id,
        blockReason.trim() || 'Blocked by Security Auditor'
      );
      setBlockTarget(null);
      setBlockReason('');
      showToast(
        res.email_sent
          ? `Blocked @${blockTarget.username} and sent email notification.`
          : `Blocked @${blockTarget.username}.`
      );
      refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to block user.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleRestoreUser = async (u: SecurityUserRecord) => {
    setOpenMenuUserId(null);
    setSubmitting(true);
    setError(null);
    try {
      await restoreSecurityUser(u.id);
      showToast(`Access restored for @${u.username}.`);
      refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to restore user.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleUnlockUser = async (u: SecurityUserRecord) => {
    setOpenMenuUserId(null);
    setSubmitting(true);
    setError(null);
    try {
      const res = await unlockSecurityUser(u.id);
      showToast(
        res.email_sent
          ? `Unlocked @${u.username} and sent email notification.`
          : `Unlocked @${u.username}.`
      );
      refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to unlock user.');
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
          ? `Approved ${u.email} as ${roleDisplayLabel(chosenRole)} and sent verification email.`
          : `Approved ${u.email} as ${roleDisplayLabel(chosenRole)}.`
      );
      refresh();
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
      showToast(`Rejected access request for ${u.email}.`);
      refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reject request.');
    } finally {
      setSubmitting(false);
    }
  };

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
      showToast(`Review saved for sign-in event #${reviewTarget.id}.`);
      refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save review.');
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
      showToast('Broadcast message sent.');
      refresh();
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

  const handleSendDirectEmail = async (e: React.FormEvent) => {
    e.preventDefault();
    setSendingEmail(true);
    setError(null);
    try {
      const res = await sendSecurityEmail({
        recipient_mode: emailMode,
        user_id: emailMode === 'user' ? emailTargetUserId : null,
        subject: emailSubject,
        message: emailBody,
        severity: emailSeverity,
      });
      setEmailSubject('');
      setEmailBody('');
      setEmailSeverity('info');
      showToast(
        res.failed_count === 0
          ? `Email delivered to ${res.sent_count} recipient(s) via Google Mail Macro.`
          : `Sent to ${res.sent_count}/${res.total_targets} recipient(s); ${res.failed_count} failed.`
      );
      refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to send email.');
    } finally {
      setSendingEmail(false);
    }
  };

  if (!canReadAudit) {
    return (
      <div className="bg-white border border-[#D9E2EC] rounded-[8px] p-8 shadow-2xs text-center max-w-lg mx-auto my-12">
        <div className="w-11 h-11 rounded-[10px] bg-[#FEF3C7] border border-[#FDE68A] flex items-center justify-center mx-auto mb-4">
          <ShieldAlert className="w-5 h-5 text-[#925000]" />
        </div>
        <h1 className="text-[18px] font-semibold text-[#172C41]">
          Security auditor clearance required
        </h1>
        <p className="text-[14px] text-[#465E73] mt-2 leading-relaxed">
          You are currently signed in as <span className="font-medium text-[#172C41]">{user?.username || 'guest'}</span>. Sign in with an Administrator or Analyst account to access the Security Auditor workspace.
        </p>
        <button
          type="button"
          onClick={onOpenAuth}
          className="mt-5 h-9 px-4 rounded-[8px] bg-[#175999] hover:bg-[#104779] text-white text-[13px] font-medium transition-colors duration-150 cursor-pointer"
        >
          Sign in
        </button>
      </div>
    );
  }

  const headerMeta = SECTION_HEADERS[subTab];
  const totalUsers = summary?.total_users ?? users.length;
  const activeUsers = summary?.active_users ?? users.filter((u) => !u.is_revoked).length;
  const revokedUsers = summary?.revoked_users ?? users.filter(u => u.is_revoked).length;
  const failedAttempts = summary?.failed_attempts ?? 0;
  const maliciousAttempts = summary?.malicious_attempts ?? 0;
  const suspectedFn = summary?.suspected_false_negatives ?? 0;
  const confirmedFn = summary?.confirmed_false_negatives ?? 0;

  return (
    <div className="space-y-6">
      {/* Clean Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-[26px] sm:text-[28px] font-semibold text-[#172C41] leading-tight">
            {headerMeta.title}
          </h1>
          <p className="text-[14px] text-[#465E73] mt-1">{headerMeta.subtitle}</p>
        </div>

        <div className="flex items-center gap-2.5 shrink-0">
          <button
            type="button"
            onClick={refresh}
            disabled={loading || loadingTab}
            className="h-9 inline-flex items-center gap-2 px-3.5 rounded-[8px] border border-[#D9E2EC] bg-white hover:bg-[#F1F6FC] text-[13px] font-medium text-[#172C41] transition-colors duration-150 cursor-pointer disabled:opacity-60 focus:outline-none focus-visible:ring-2 focus-visible:ring-[#175999]/40"
          >
            <RefreshCw className={`w-4 h-4 text-[#465E73] ${loading || loadingTab ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
          {isAdmin && (
            <button
              type="button"
              onClick={() => setIsAddOpen(true)}
              className="h-9 inline-flex items-center gap-2 px-4 rounded-[8px] bg-[#175999] hover:bg-[#104779] text-white text-[13px] font-medium transition-colors duration-150 cursor-pointer shadow-2xs focus:outline-none focus-visible:ring-2 focus-visible:ring-[#175999]/50"
            >
              <UserPlus className="w-4 h-4" />
              <span>Add user</span>
            </button>
          )}
        </div>
      </div>

      {/* Feedback Banners */}
      {toast && (
        <div
          role="status"
          className="px-4 py-3 rounded-[8px] bg-[#ECFDF3] border border-[#ABEFC6] text-[#087443] text-[13px] flex items-center justify-between gap-3"
        >
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            <span>{toast}</span>
          </div>
          <button
            type="button"
            onClick={() => setToast(null)}
            aria-label="Dismiss message"
            className="p-0.5 rounded hover:bg-[#D1FADF] cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="px-4 py-3 rounded-[8px] bg-[#FEF3F2] border border-[#FECDCA] text-[#B42318] text-[13px] flex items-center justify-between gap-3"
        >
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
          <button
            type="button"
            onClick={() => setError(null)}
            aria-label="Dismiss error"
            className="p-0.5 rounded hover:bg-[#FEE4E2] cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* Four Statistics Cards */}
      <section aria-label="Security overview metrics" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
        {/* 1. Registered users */}
        <div className="bg-white border border-[#D9E2EC] rounded-[10px] p-5 shadow-2xs flex flex-col justify-between">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[13px] font-medium text-[#465E73]">Registered users</span>
            <div className="w-8 h-8 rounded-[8px] bg-[#EAF2FA] flex items-center justify-center">
              <Users className="w-4 h-4 text-[#175999]" />
            </div>
          </div>
          <div className="text-[30px] font-semibold text-[#172C41] mt-3 leading-none sa-tabular">
            {totalUsers}
          </div>
          <div className="text-[12px] text-[#087443] font-medium mt-3">
            {activeUsers} {pluralize(activeUsers, 'active account')}
          </div>
        </div>

        {/* 2. Revoked accounts */}
        <div className="bg-white border border-[#D9E2EC] rounded-[10px] p-5 shadow-2xs flex flex-col justify-between">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[13px] font-medium text-[#465E73]">Revoked accounts</span>
            <div
              className={`w-8 h-8 rounded-[8px] flex items-center justify-center ${
                revokedUsers > 0 ? 'bg-[#FEF3F2]' : 'bg-[#F3F6FA]'
              }`}
            >
              <ShieldOff
                className={`w-4 h-4 ${revokedUsers > 0 ? 'text-[#B42318]' : 'text-[#465E73]'}`}
              />
            </div>
          </div>
          <div
            className={`text-[30px] font-semibold mt-3 leading-none sa-tabular ${
              revokedUsers > 0 ? 'text-[#B42318]' : 'text-[#172C41]'
            }`}
          >
            {revokedUsers}
          </div>
          <div className="text-[12px] text-[#465E73] mt-3">
            {revokedUsers === 0
              ? 'No revoked accounts'
              : `${revokedUsers} ${pluralize(revokedUsers, 'account')} suspended`}
          </div>
        </div>

        {/* 3. Failed and suspicious sign-ins */}
        <div className="bg-white border border-[#D9E2EC] rounded-[10px] p-5 shadow-2xs flex flex-col justify-between">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[13px] font-medium text-[#465E73]">
              Failed and suspicious sign-ins
            </span>
            <div
              className={`w-8 h-8 rounded-[8px] flex items-center justify-center ${
                failedAttempts > 0 ? 'bg-[#FFFAEB]' : 'bg-[#F3F6FA]'
              }`}
            >
              <AlertTriangle
                className={`w-4 h-4 ${failedAttempts > 0 ? 'text-[#925000]' : 'text-[#465E73]'}`}
              />
            </div>
          </div>
          <div
            className={`text-[30px] font-semibold mt-3 leading-none sa-tabular ${
              failedAttempts > 0 ? 'text-[#925000]' : 'text-[#172C41]'
            }`}
          >
            {summary ? failedAttempts : '—'}
          </div>
          <div
            className={`text-[12px] mt-3 ${
              maliciousAttempts > 0 ? 'text-[#B42318] font-medium' : 'text-[#465E73]'
            }`}
          >
            {summary ? `${maliciousAttempts} flagged as malicious` : '—'}
          </div>
        </div>

        {/* 4. False negatives */}
        <div className="bg-white border border-[#D9E2EC] rounded-[10px] p-5 shadow-2xs flex flex-col justify-between">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[13px] font-medium text-[#465E73]">False negatives</span>
            <div className="w-8 h-8 rounded-[8px] bg-[#EAF2FA] flex items-center justify-center">
              <ShieldAlert className="w-4 h-4 text-[#175999]" />
            </div>
          </div>
          <div className="text-[30px] font-semibold text-[#172C41] mt-3 leading-none sa-tabular">
            {summary ? suspectedFn + confirmedFn : '—'}
          </div>
          <div className="text-[12px] text-[#465E73] mt-3">
            {summary ? `${suspectedFn} suspected · ${confirmedFn} confirmed` : '—'}
          </div>
        </div>
      </section>

      {/* TAB 1: User Management */}
      {subTab === 'users' && (
        <section className="bg-white border border-[#D9E2EC] rounded-[8px] shadow-2xs">
          {/* Toolbar */}
          <div className="p-5 border-b border-[#D9E2EC] flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
            <div className="flex items-center gap-2.5">
              <h2 className="text-[18px] font-semibold text-[#172C41]">User directory</h2>
              <span className="px-2 py-0.5 rounded-full bg-[#F3F6FA] border border-[#D9E2EC] text-[12px] font-medium text-[#465E73] sa-tabular">
                {filteredUsers.length === users.length
                  ? `${users.length} ${pluralize(users.length, 'user')}`
                  : `${filteredUsers.length} of ${users.length}`}
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <div className="relative flex-1 sm:flex-initial sm:w-64">
                <Search className="w-4 h-4 text-[#465E73] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  type="search"
                  value={userSearch}
                  onChange={(e) => setUserSearch(e.target.value)}
                  placeholder="Search name, username, email..."
                  aria-label="Search users"
                  className="w-full h-9 pl-9 pr-3 rounded-[8px] border border-[#D9E2EC] bg-white text-[13px] text-[#172C41] placeholder:text-[#465E73] focus:outline-none focus:border-[#175999] focus:ring-2 focus:ring-[#175999]/15 transition-all duration-150"
                />
              </div>

              <select
                value={roleFilter}
                onChange={(e) => setRoleFilter(e.target.value)}
                aria-label="Filter by role"
                className="h-9 px-3 rounded-[8px] border border-[#D9E2EC] bg-white text-[13px] text-[#172C41] focus:outline-none focus:border-[#175999] focus:ring-2 focus:ring-[#175999]/15"
              >
                <option value="all">All roles</option>
                <option value="admin">Security Auditor</option>
                <option value="operator">Operator</option>
                <option value="analyst">Analyst</option>
                <option value="viewer">Viewer</option>
              </select>

              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                aria-label="Filter by status"
                className="h-9 px-3 rounded-[8px] border border-[#D9E2EC] bg-white text-[13px] text-[#172C41] focus:outline-none focus:border-[#175999] focus:ring-2 focus:ring-[#175999]/15"
              >
                <option value="all">All statuses</option>
                <option value="active">Active</option>
                <option value="blocked">Blocked</option>
                <option value="cooldown">15m cooldown</option>
                <option value="revoked">Revoked</option>
                <option value="pending">Pending approval</option>
                <option value="rejected">Rejected</option>
              </select>

              {hasActiveUserFilters && (
                <button
                  type="button"
                  onClick={clearUserFilters}
                  className="h-9 px-3 rounded-[8px] text-[13px] font-medium text-[#175999] hover:bg-[#EAF2FA] transition-colors duration-150 cursor-pointer"
                >
                  Clear filters
                </button>
              )}
            </div>
          </div>

          {/* Table */}
          <div className="overflow-x-auto" ref={menuContainerRef}>
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-[#E8EFF7] border-b border-[#D9E2EC] text-[13px] font-semibold text-[#10365B]">
                  <th className="py-3 px-5">User</th>
                  <th className="py-3 px-4">Role</th>
                  <th className="py-3 px-4">Contact details</th>
                  <th className="py-3 px-4">Last sign-in</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#D9E2EC] text-[13px]">
                {filteredUsers.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="py-12 px-5 text-center text-[#465E73]">
                      {hasActiveUserFilters
                        ? 'No users match the selected filters.'
                        : 'No registered users found.'}
                    </td>
                  </tr>
                ) : (
                  filteredUsers.map((u) => {
                    const statusKey = getAccountStatusKey(u);
                    const isSelf = u.username === user?.username;
                    return (
                      <tr
                        key={u.id}
                        className="hover:bg-[#F1F6FC]/80 transition-colors duration-150"
                      >
                        {/* User */}
                        <td className="py-3.5 px-5">
                          <div className="flex items-center gap-3 min-w-[180px]">
                            <div className="w-9 h-9 rounded-full bg-[#EAF2FA] border border-[#DBEAFE] text-[#175999] text-[12px] font-semibold flex items-center justify-center shrink-0">
                              {getUserInitials(u.full_name, u.username)}
                            </div>
                            <div className="min-w-0">
                              <div className="text-[14px] font-medium text-[#172C41] truncate">
                                {u.full_name}
                              </div>
                              <div className="text-[12px] text-[#465E73] truncate">
                                @{u.username}
                              </div>
                            </div>
                          </div>
                        </td>

                        {/* Role & Dashboard Rights */}
                        <td className="py-3.5 px-4 whitespace-nowrap">
                          <div className="flex flex-col gap-1 items-start">
                            <span className="inline-flex items-center px-2.5 py-1 rounded-[6px] bg-[#F3F6FA] border border-[#D9E2EC] text-[12px] font-medium text-[#465E73]">
                              {roleDisplayLabel(u.role)}
                            </span>
                            <div className="flex flex-wrap gap-1">
                              {(u.allowed_dashboards && u.allowed_dashboards.length > 0
                                ? u.allowed_dashboards
                                : u.role === 'admin'
                                  ? (['security-auditor'] as DashboardPortal[])
                                  : (['command-center'] as DashboardPortal[])
                              ).map((portal) => (
                                <span
                                  key={portal}
                                  className="inline-flex items-center px-1.5 py-0.5 rounded bg-[#EAF2FA] text-[#175999] text-[11px] font-medium"
                                >
                                  {PORTAL_CATALOG[portal]?.badgeLabel ?? portal}
                                </span>
                              ))}
                            </div>
                          </div>
                        </td>

                        {/* Contact details */}
                        <td className="py-3.5 px-4">
                          <div className="space-y-1 min-w-[190px]">
                            <div className="flex items-center gap-1.5 text-[13px] text-[#172C41]">
                              <Mail className="w-3.5 h-3.5 text-[#465E73] shrink-0" />
                              <span className="truncate max-w-[220px]">{u.email}</span>
                            </div>
                            {u.phone_number ? (
                              <div className="flex items-center gap-1.5 text-[12px] text-[#465E73]">
                                <Phone className="w-3.5 h-3.5 text-[#465E73] shrink-0" />
                                <span>{u.phone_number}</span>
                              </div>
                            ) : (
                              <div className="text-[12px] text-[#465E73] pl-5">—</div>
                            )}
                          </div>
                        </td>

                        {/* Last sign-in */}
                        <td className="py-3.5 px-4 whitespace-nowrap">
                          <div className="text-[13px] text-[#172C41]">
                            {formatDateTime(u.last_signed_in_at)}
                          </div>
                          {u.last_signed_in_ip && (
                            <div className="font-mono text-[12px] text-[#465E73] mt-0.5">
                              {u.last_signed_in_ip}
                            </div>
                          )}
                        </td>

                        {/* Status (Account Access + Presence) */}
                        <td className="py-3.5 px-4">
                          <div className="flex flex-col items-start gap-1">
                            {statusKey === 'active' && (
                              <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-[#ECFDF3] border border-[#ABEFC6] text-[#087443] text-[12px] font-medium">
                                <span className="w-1.5 h-1.5 rounded-full bg-[#087443]" />
                                Active
                              </span>
                            )}
                            {statusKey === 'blocked' && (
                              <span
                                title={u.locked_reason || undefined}
                                className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-[#FEF3F2] border border-[#FECDCA] text-[#B42318] text-[12px] font-medium"
                              >
                                <span className="w-1.5 h-1.5 rounded-full bg-[#B42318]" />
                                Blocked
                              </span>
                            )}
                            {statusKey === 'cooldown' && (
                              <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-[#FFFAEB] border border-[#FEDF89] text-[#925000] text-[12px] font-medium">
                                <span className="w-1.5 h-1.5 rounded-full bg-[#925000]" />
                                15m cooldown
                              </span>
                            )}
                            {statusKey === 'revoked' && (
                              <span
                                title={u.revoked_reason || undefined}
                                className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-[#FEF3F2] border border-[#FECDCA] text-[#B42318] text-[12px] font-medium"
                              >
                                <span className="w-1.5 h-1.5 rounded-full bg-[#B42318]" />
                                Revoked
                              </span>
                            )}
                            {statusKey === 'pending' && (
                              <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-[#FFFAEB] border border-[#FEDF89] text-[#925000] text-[12px] font-medium">
                                <span className="w-1.5 h-1.5 rounded-full bg-[#925000]" />
                                Pending approval
                              </span>
                            )}
                            {statusKey === 'rejected' && (
                              <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-[#F3F6FA] border border-[#D9E2EC] text-[#465E73] text-[12px] font-medium">
                                Rejected
                              </span>
                            )}

                            {/* Work availability status (independent of account access) */}
                            <WorkStatusBadge
                              status={u.availability_status}
                              className="w-fit"
                            />
                          </div>
                        </td>

                        {/* Actions */}
                        <td className="py-3.5 px-5 text-right whitespace-nowrap">
                          {isAdmin ? (
                            <div className="inline-flex items-center justify-end gap-1.5 relative">
                              <button
                                type="button"
                                onClick={() => openEditModal(u)}
                                className="h-8 px-2.5 rounded-[6px] border border-[#D9E2EC] bg-white hover:bg-[#F1F6FC] text-[12px] font-medium text-[#172C41] transition-colors duration-150 cursor-pointer"
                              >
                                Edit credentials
                              </button>

                              <button
                                type="button"
                                aria-label={`More actions for ${u.full_name}`}
                                aria-expanded={openMenuUserId === u.id}
                                onClick={() =>
                                  setOpenMenuUserId((curr) => (curr === u.id ? null : u.id))
                                }
                                className="h-8 w-8 inline-flex items-center justify-center rounded-[6px] border border-[#D9E2EC] bg-white hover:bg-[#F1F6FC] text-[#465E73] transition-colors duration-150 cursor-pointer"
                              >
                                <MoreVertical className="w-4 h-4" />
                              </button>

                              {openMenuUserId === u.id && (
                                <div className="absolute right-0 top-9 w-48 bg-white border border-[#D9E2EC] rounded-[8px] shadow-lg py-1 z-30 text-left">
                                  {(statusKey === 'blocked' || statusKey === 'cooldown') && (
                                    <button
                                      type="button"
                                      onClick={() => handleUnlockUser(u)}
                                      className="w-full px-3.5 py-2 text-[13px] text-[#175999] hover:bg-[#EAF2FA] font-medium text-left cursor-pointer"
                                    >
                                      Unlock account
                                    </button>
                                  )}
                                  {!u.is_locked && !u.is_revoked && !isSelf && (
                                    <button
                                      type="button"
                                      onClick={() => {
                                        setOpenMenuUserId(null);
                                        setBlockTarget(u);
                                        setBlockReason('');
                                      }}
                                      className="w-full px-3.5 py-2 text-[13px] text-[#925000] hover:bg-[#FFFAEB] font-medium text-left cursor-pointer"
                                    >
                                      Block account
                                    </button>
                                  )}
                                  {u.is_revoked ? (
                                    <button
                                      type="button"
                                      onClick={() => handleRestoreUser(u)}
                                      className="w-full px-3.5 py-2 text-[13px] text-[#087443] hover:bg-[#ECFDF3] font-medium text-left cursor-pointer"
                                    >
                                      Restore access
                                    </button>
                                  ) : (
                                    !isSelf && (
                                      <button
                                        type="button"
                                        onClick={() => {
                                          setOpenMenuUserId(null);
                                          setRevokeTarget(u);
                                          setRevokeReason('');
                                        }}
                                        className="w-full px-3.5 py-2 text-[13px] text-[#B42318] hover:bg-[#FEF3F2] font-medium text-left cursor-pointer"
                                      >
                                        Revoke access
                                      </button>
                                    )
                                  )}
                                  {isSelf && (
                                    <div className="px-3.5 py-2 text-[12px] text-[#465E73]">
                                      Current active session
                                    </div>
                                  )}
                                </div>
                              )}
                            </div>
                          ) : (
                            <span className="text-[12px] text-[#465E73]">View only</span>
                          )}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* TAB 2: Access Requests */}
      {subTab === 'pending' && (
        <section className="bg-white border border-[#D9E2EC] rounded-[8px] shadow-2xs">
          <div className="p-5 border-b border-[#D9E2EC] flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2.5">
              <h2 className="text-[18px] font-semibold text-[#172C41]">Pending access requests</h2>
              <span className="px-2 py-0.5 rounded-full bg-[#F3F6FA] border border-[#D9E2EC] text-[12px] font-medium text-[#465E73] sa-tabular">
                {pendingUsers.length}
              </span>
            </div>
            <span className="text-[13px] text-[#465E73]">
              Assign a role if needed, then approve to send an email verification notice.
            </span>
          </div>

          {pendingUsers.length === 0 ? (
            <div className="py-12 px-5 text-center text-[14px] text-[#465E73]">
              No pending access requests at this time.
            </div>
          ) : (
            <div className="divide-y divide-[#D9E2EC]">
              {pendingUsers.map((pu) => (
                <div
                  key={pu.id}
                  className="p-5 flex flex-col md:flex-row md:items-center md:justify-between gap-4 hover:bg-[#F1F6FC]/60 transition-colors duration-150"
                >
                  <div className="flex items-start gap-3">
                    <div className="w-10 h-10 rounded-full bg-[#EAF2FA] border border-[#DBEAFE] text-[#175999] text-[13px] font-semibold flex items-center justify-center shrink-0">
                      {getUserInitials(pu.full_name, pu.username)}
                    </div>
                    <div>
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="text-[14px] font-semibold text-[#172C41]">
                          {pu.full_name}
                        </span>
                        <span className="px-2 py-0.5 rounded-[6px] bg-[#EAF2FA] text-[#175999] text-[12px] font-medium">
                          Requested: {pu.role === 'analyst' ? 'AI Analyst' : 'Command Centre'}
                        </span>
                      </div>
                      <div className="text-[13px] text-[#465E73] mt-1">
                        {pu.email}
                        {pu.phone_number ? ` · ${pu.phone_number}` : ''} · Requested{' '}
                        {formatDateTime(pu.created_at)}
                      </div>
                    </div>
                  </div>

                  {isAdmin && (
                    <div className="flex flex-wrap items-center gap-2.5">
                      <select
                        aria-label={`Assign role for ${pu.email}`}
                        value={pendingRoles[pu.id] ?? pu.role}
                        onChange={(e) =>
                          setPendingRoles((prev) => ({
                            ...prev,
                            [pu.id]: e.target.value as BackendRole,
                          }))
                        }
                        className="h-9 px-3 rounded-[8px] border border-[#D9E2EC] bg-white text-[13px] text-[#172C41]"
                      >
                        <option value="operator">Command Centre (Operator)</option>
                        <option value="analyst">AI Analyst</option>
                        <option value="viewer">Viewer</option>
                        <option value="admin">Security Auditor</option>
                      </select>
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => handleApproveUser(pu)}
                        className="h-9 px-3.5 rounded-[8px] bg-[#175999] hover:bg-[#104779] disabled:opacity-50 text-white text-[13px] font-medium transition-colors duration-150 cursor-pointer"
                      >
                        Approve &amp; verify email
                      </button>
                      <button
                        type="button"
                        disabled={submitting}
                        onClick={() => handleRejectUser(pu)}
                        className="h-9 px-3.5 rounded-[8px] border border-[#FECDCA] bg-white hover:bg-[#FEF3F2] disabled:opacity-50 text-[#B42318] text-[13px] font-medium transition-colors duration-150 cursor-pointer"
                      >
                        Reject
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {/* TAB 3: Login Activity */}
      {subTab === 'attempts' && (
        <section className="bg-white border border-[#D9E2EC] rounded-[8px] shadow-2xs">
          <div className="p-5 border-b border-[#D9E2EC] flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-[18px] font-semibold text-[#172C41]">Authentication events</h2>
            <div className="inline-flex items-center p-1 rounded-[8px] bg-[#F3F6FA] border border-[#D9E2EC] gap-1">
              {(
                [
                  { id: 'all', label: 'All activity' },
                  { id: 'failed', label: 'Failed attempts' },
                  { id: 'malicious', label: 'Malicious & suspected' },
                ] as const
              ).map((f) => (
                <button
                  key={f.id}
                  type="button"
                  onClick={() => setAttemptFilter(f.id)}
                  className={`px-3 py-1.5 rounded-[6px] text-[12px] font-medium transition-colors duration-150 cursor-pointer ${
                    attemptFilter === f.id
                      ? 'bg-white text-[#172C41] shadow-2xs'
                      : 'text-[#465E73] hover:text-[#172C41]'
                  }`}
                >
                  {f.label}
                </button>
              ))}
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-[#E8EFF7] border-b border-[#D9E2EC] text-[13px] font-semibold text-[#10365B]">
                  <th className="py-3 px-5">Timestamp</th>
                  <th className="py-3 px-4">Account</th>
                  <th className="py-3 px-4">IP address</th>
                  <th className="py-3 px-4">Outcome</th>
                  <th className="py-3 px-4">Assessment</th>
                  <th className="py-3 px-5 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#D9E2EC] text-[13px]">
                {loadingTab ? (
                  <tr><td colSpan={6} className="p-6 text-center">Loading sign-ins…</td></tr>
                ) : attempts.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="py-12 px-5 text-center text-[#465E73]">
                      No authentication events match the selected filter.
                    </td>
                  </tr>
                ) : (
                  attempts.map((a) => (
                    <tr
                      key={a.id}
                      className="hover:bg-[#F1F6FC]/80 transition-colors duration-150"
                    >
                      <td className="py-3.5 px-5 text-[#465E73] whitespace-nowrap">
                        {formatDateTime(a.created_at)}
                      </td>
                      <td className="py-3.5 px-4">
                        <div className="font-medium text-[#172C41]">@{a.username}</div>
                        <div className="text-[12px] text-[#465E73]">Stage: {a.stage}</div>
                      </td>
                      <td className="py-3.5 px-4 font-mono text-[12px] text-[#465E73]">
                        {a.ip_address}
                      </td>
                      <td className="py-3.5 px-4">
                        <span
                          className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-[12px] font-medium capitalize ${
                            a.outcome === 'success'
                              ? 'bg-[#ECFDF3] text-[#087443]'
                              : a.outcome === 'blocked'
                              ? 'bg-[#FEF3F2] text-[#B42318]'
                              : 'bg-[#FFFAEB] text-[#925000]'
                          }`}
                        >
                          {a.outcome}
                        </span>
                        {a.failure_reason && (
                          <div className="font-mono text-[11px] text-[#B42318] mt-1">
                            {a.failure_reason}
                          </div>
                        )}
                      </td>
                      <td className="py-3.5 px-4">
                        <div className="flex items-center gap-1.5 flex-wrap">
                          {a.is_malicious && (
                            <span className="px-2 py-0.5 rounded-[6px] bg-[#FEF3F2] border border-[#FECDCA] text-[#B42318] text-[11px] font-medium">
                              Malicious
                            </span>
                          )}
                          <span className="px-2 py-0.5 rounded-[6px] bg-[#F3F6FA] border border-[#D9E2EC] text-[#465E73] text-[11px] font-medium">
                            FN: {a.false_negative_status.replace('_', ' ')}
                          </span>
                        </div>
                        {a.auditor_notes && (
                          <div className="text-[12px] text-[#465E73] mt-1 max-w-[220px] truncate">
                            {a.auditor_notes}
                          </div>
                        )}
                      </td>
                      <td className="py-3.5 px-5 text-right">
                        <button
                          type="button"
                          onClick={() => openReviewModal(a)}
                          className="h-8 px-3 rounded-[6px] border border-[#D9E2EC] bg-white hover:bg-[#F1F6FC] text-[12px] font-medium text-[#175999] transition-colors duration-150 cursor-pointer"
                        >
                          Review
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* TAB 4: Audit Logs */}
      {subTab === 'audit' && (
        <section className="bg-white border border-[#D9E2EC] rounded-[8px] shadow-2xs overflow-hidden">
          <div className="p-5 border-b border-[#D9E2EC] flex items-center justify-between">
            <h2 className="text-[18px] font-semibold text-[#172C41]">Authentication audit trail</h2>
            <span className="text-[12px] text-[#465E73] sa-tabular">
              Showing {showAllAuditLogs ? auditLogs.length : Math.min(6, auditLogs.length)} of{' '}
              {auditLogs.length}
            </span>
          </div>

          <div
            className={`overflow-x-auto ${
              showAllAuditLogs ? 'max-h-[380px] overflow-y-auto' : ''
            }`}
          >
            <table className="w-full text-left border-collapse">
              <thead className="sticky top-0 z-10">
                <tr className="bg-[#F3F6FA] border-b border-[#D9E2EC] text-[12px] font-medium text-[#465E73]">
                  <th className="py-3 px-5">Timestamp</th>
                  <th className="py-3 px-4">Actor</th>
                  <th className="py-3 px-4">Event</th>
                  <th className="py-3 px-4">Resource</th>
                  <th className="py-3 px-5">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#D9E2EC] text-[13px]">
                {loadingTab ? (
                  <tr><td colSpan={5} className="p-6 text-center">Loading audit logs…</td></tr>
                ) : auditLogs.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="py-12 px-5 text-center text-[#465E73]">
                      No authentication audit events recorded yet.
                    </td>
                  </tr>
                ) : (
                  (showAllAuditLogs ? auditLogs : auditLogs.slice(0, 6)).map((log) => (
                    <tr
                      key={log.id}
                      className="hover:bg-[#F1F6FC]/80 transition-colors duration-150"
                    >
                      <td className="py-3.5 px-5 text-[#465E73] whitespace-nowrap">
                        {formatDateTime(log.created_at)}
                      </td>
                      <td className="py-3.5 px-4">
                        <span className="font-medium text-[#172C41]">{log.actor_sub}</span>{' '}
                        <span className="text-[12px] text-[#465E73]">
                          ({roleDisplayLabel(log.actor_role)})
                        </span>
                      </td>
                      <td className="py-3.5 px-4 font-mono text-[12px] text-[#175999]">
                        {log.action}
                      </td>
                      <td className="py-3.5 px-4 font-mono text-[12px] text-[#465E73]">
                        {log.resource_type}:{log.resource_id}
                      </td>
                      <td className="py-3.5 px-5 font-mono text-[12px] text-[#465E73] max-w-xs truncate">
                        {JSON.stringify(log.details_json)}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          {auditLogs.length > 6 && (
            <div className="px-5 py-3 bg-[#F3F6FA] border-t border-[#D9E2EC] flex items-center justify-between text-[13px]">
              <span className="text-[#465E73] sa-tabular">
                {showAllAuditLogs
                  ? `Showing all ${auditLogs.length} entries`
                  : `Showing top 6 of ${auditLogs.length} entries`}
              </span>
              <button
                type="button"
                onClick={() => setShowAllAuditLogs((prev) => !prev)}
                className="h-8 px-3 rounded-[6px] bg-white border border-[#D9E2EC] hover:bg-[#F1F6FC] text-[12px] font-medium text-[#175999] transition-colors duration-150 cursor-pointer"
              >
                {showAllAuditLogs ? 'Show top 6' : `Show more (${auditLogs.length - 6})`}
              </button>
            </div>
          )}
        </section>
      )}

      {/* TAB 5: Messages */}
      {subTab === 'messages' && (
        <section className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          <div className="lg:col-span-5 bg-white border border-[#D9E2EC] rounded-[8px] p-6 shadow-2xs">
            <h2 className="text-[18px] font-semibold text-[#172C41] mb-1">
              New broadcast message
            </h2>
            <p className="text-[13px] text-[#465E73] mb-5">
              Sent messages appear immediately in the notification bell of targeted portals.
            </p>
            <form onSubmit={handleSendBroadcast} className="space-y-4">
              <div>
                <label className="block text-[13px] font-medium text-[#344054] mb-1.5">
                  Subject
                </label>
                <input
                  type="text"
                  required
                  minLength={2}
                  value={msgTitle}
                  onChange={(e) => setMsgTitle(e.target.value)}
                  placeholder="e.g. Scheduled credential rotation"
                  className="w-full h-9 rounded-[8px] border border-[#D9E2EC] px-3 text-[13px] text-[#172C41] focus:outline-none focus:border-[#175999] focus:ring-2 focus:ring-[#175999]/15"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[13px] font-medium text-[#344054] mb-1.5">
                    Target portal
                  </label>
                  <select
                    value={msgPortal}
                    onChange={(e) => setMsgPortal(e.target.value as BroadcastPortal)}
                    className="w-full h-9 rounded-[8px] border border-[#D9E2EC] px-3 text-[13px] bg-white text-[#172C41] focus:outline-none focus:border-[#175999]"
                  >
                    <option value="all">All portals</option>
                    <option value="command-center">Command Centre</option>
                    <option value="ai-portal">AI Portal</option>
                    <option value="security-auditor">Security Auditor</option>
                  </select>
                </div>
                <div>
                  <label className="block text-[13px] font-medium text-[#344054] mb-1.5">
                    Severity
                  </label>
                  <select
                    value={msgSeverity}
                    onChange={(e) => setMsgSeverity(e.target.value as BroadcastSeverity)}
                    className="w-full h-9 rounded-[8px] border border-[#D9E2EC] px-3 text-[13px] bg-white text-[#172C41] focus:outline-none focus:border-[#175999]"
                  >
                    <option value="info">Informational</option>
                    <option value="warning">Warning</option>
                    <option value="critical">Critical</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="block text-[13px] font-medium text-[#344054] mb-1.5">
                  Message
                </label>
                <textarea
                  required
                  minLength={2}
                  rows={4}
                  value={msgBody}
                  onChange={(e) => setMsgBody(e.target.value)}
                  placeholder="Enter announcement details..."
                  className="w-full rounded-[8px] border border-[#D9E2EC] p-3 text-[13px] text-[#172C41] focus:outline-none focus:border-[#175999] focus:ring-2 focus:ring-[#175999]/15"
                />
              </div>

              <button
                type="submit"
                disabled={submitting}
                className="w-full h-9 rounded-[8px] bg-[#175999] hover:bg-[#104779] disabled:opacity-60 text-white text-[13px] font-medium inline-flex items-center justify-center gap-2 transition-colors duration-150 cursor-pointer"
              >
                <Send className="w-4 h-4" />
                <span>{submitting ? 'Sending...' : 'Send broadcast'}</span>
              </button>
            </form>
          </div>

          <div className="lg:col-span-7 bg-white border border-[#D9E2EC] rounded-[8px] p-6 shadow-2xs">
            <div className="flex items-center justify-between mb-4 pb-3 border-b border-[#D9E2EC]">
              <h2 className="text-[18px] font-semibold text-[#172C41]">Sent broadcasts</h2>
              <span className="text-[12px] text-[#465E73] sa-tabular">
                {broadcasts.length} {pluralize(broadcasts.length, 'message')}
              </span>
            </div>

            <div className="max-h-[420px] overflow-y-auto divide-y divide-[#D9E2EC]">
              {loadingTab ? (
                <p className="p-6 text-center">Loading messages…</p>
              ) : broadcasts.length === 0 ? (
                <div className="py-12 text-center text-[14px] text-[#465E73]">
                  No broadcast messages sent yet.
                </div>
              ) : (
                broadcasts.map((b) => (
                  <div key={b.id} className="py-3.5 space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[14px] font-semibold text-[#172C41]">{b.title}</span>
                      <div className="flex items-center gap-2 shrink-0">
                        <span className="px-2 py-0.5 rounded-[6px] bg-[#F3F6FA] border border-[#D9E2EC] text-[11px] font-medium text-[#465E73]">
                          {b.target_portal}
                        </span>
                        <span
                          className={`px-2 py-0.5 rounded-[6px] text-[11px] font-medium capitalize ${
                            b.severity === 'critical'
                              ? 'bg-[#FEF3F2] text-[#B42318]'
                              : b.severity === 'warning'
                              ? 'bg-[#FFFAEB] text-[#925000]'
                              : 'bg-[#EAF2FA] text-[#175999]'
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
                            aria-label={`Delete notification ${b.title}`}
                            className="p-1.5 rounded-[6px] text-[#465E73] hover:text-[#B42318] hover:bg-[#FEF3F2] transition-colors duration-150 cursor-pointer"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </div>
                    </div>
                    <p className="text-[13px] text-[#465E73] leading-relaxed">{b.body}</p>
                    <div className="text-[12px] text-[#465E73]">
                      Sent by {b.sender_sub} · {formatDateTime(b.created_at)}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </section>
      )}

      {subTab === 'email' && (
        <section className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          {/* Left Column: Quota + Direct Email Composer */}
          <div className="lg:col-span-5 bg-white border border-[#D9E2EC] rounded-[8px] p-6 shadow-2xs space-y-4">
            <div>
              <h2 className="text-[18px] font-semibold text-[#172C41] mb-1">
                Direct Email Dispatch (Google Macro)
              </h2>
              <p className="text-[13px] text-[#465E73]">
                Send a normal unboxed email to all approved users or a specific user. Each email carries a unique Application Code for reply tracking.
              </p>
            </div>

            {emailUsage && (
              <div className="rounded-[8px] border border-[#D9E2EC] bg-[#F8FAFC] p-3 space-y-2">
                <div className="flex items-center justify-between text-[12px]">
                  <span className="font-semibold text-[#172C41]">
                    Daily Mail Quota Used (All Emails)
                  </span>
                  <span className="font-mono font-bold text-[#175999] sa-tabular">
                    {emailUsage.used_today} / {emailUsage.daily_limit}
                  </span>
                </div>
                <div className="w-full h-2 rounded-full bg-[#E2E8F0] overflow-hidden">
                  <div
                    className={`h-full transition-all duration-300 ${
                      emailUsage.used_today >= 90
                        ? 'bg-[#DC2626]'
                        : emailUsage.used_today >= 70
                          ? 'bg-[#D97706]'
                          : 'bg-[#0F766E]'
                    }`}
                    style={{
                      width: `${Math.min(
                        100,
                        Math.round((emailUsage.used_today / Math.max(1, emailUsage.daily_limit)) * 100)
                      )}%`,
                    }}
                  />
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#465E73]">
                  <span>{emailUsage.remaining_today} remaining today</span>
                  <span className="font-mono">
                    OTP: {emailUsage.breakdown.otp ?? 0} · Reset: {emailUsage.breakdown.password_reset ?? 0} · Portals: {emailUsage.breakdown.portal_access ?? 0} · Status: {emailUsage.breakdown.account_status ?? 0} · Direct: {emailUsage.breakdown.auditor_email ?? 0}
                  </span>
                </div>
              </div>
            )}

            <form onSubmit={handleSendDirectEmail} className="space-y-3.5">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[12px] font-medium text-[#344054] mb-1">
                    Recipients
                  </label>
                  <select
                    value={emailMode}
                    onChange={(e) => setEmailMode(e.target.value as 'all' | 'user')}
                    className="w-full h-9 rounded-[8px] border border-[#D9E2EC] px-3 text-[13px] bg-white text-[#172C41] focus:outline-none focus:border-[#175999]"
                  >
                    <option value="all">All Approved Users</option>
                    <option value="user">Specific User</option>
                  </select>
                </div>
                <div>
                  <label className="block text-[12px] font-medium text-[#344054] mb-1">
                    Category
                  </label>
                  <select
                    value={emailSeverity}
                    onChange={(e) => setEmailSeverity(e.target.value as BroadcastSeverity)}
                    className="w-full h-9 rounded-[8px] border border-[#D9E2EC] px-3 text-[13px] bg-white text-[#172C41] focus:outline-none focus:border-[#175999]"
                  >
                    <option value="info">General</option>
                    <option value="warning">Advisory</option>
                    <option value="critical">Urgent</option>
                  </select>
                </div>
              </div>

              {emailMode === 'user' && (
                <div>
                  <label className="block text-[12px] font-medium text-[#344054] mb-1">
                    Select user
                  </label>
                  <select
                    required
                    value={emailTargetUserId}
                    onChange={(e) => setEmailTargetUserId(e.target.value)}
                    className="w-full h-9 rounded-[8px] border border-[#D9E2EC] px-3 text-[13px] bg-white text-[#172C41] focus:outline-none focus:border-[#175999]"
                  >
                    <option value="">Choose a user...</option>
                    {users
                      .filter((u) => Boolean(u.email))
                      .map((u) => (
                        <option key={u.id} value={u.id}>
                          {u.full_name} (@{u.username}) — {u.email}
                        </option>
                      ))}
                  </select>
                </div>
              )}

              <div>
                <label className="block text-[12px] font-medium text-[#344054] mb-1">
                  Email subject
                </label>
                <input
                  type="text"
                  required
                  minLength={2}
                  value={emailSubject}
                  onChange={(e) => setEmailSubject(e.target.value)}
                  placeholder="e.g. Authenticator Implementation"
                  className="w-full h-9 rounded-[8px] border border-[#D9E2EC] px-3 text-[13px] text-[#172C41] focus:outline-none focus:border-[#175999]"
                />
              </div>

              <div>
                <label className="block text-[12px] font-medium text-[#344054] mb-1">
                  Email body
                </label>
                <textarea
                  required
                  minLength={2}
                  rows={5}
                  value={emailBody}
                  onChange={(e) => setEmailBody(e.target.value)}
                  placeholder="Write your email message..."
                  className="w-full rounded-[8px] border border-[#D9E2EC] p-3 text-[13px] text-[#172C41] focus:outline-none focus:border-[#175999]"
                />
              </div>

              <button
                type="submit"
                disabled={sendingEmail || (emailMode === 'user' && !emailTargetUserId)}
                className="w-full h-9 rounded-[8px] bg-[#0F766E] hover:bg-[#115E59] disabled:opacity-60 text-white text-[13px] font-medium inline-flex items-center justify-center gap-2 transition-colors duration-150 cursor-pointer"
              >
                <Mail className="w-4 h-4" />
                <span>
                  {sendingEmail
                    ? 'Dispatching Email...'
                    : emailMode === 'all'
                      ? 'Send Email to All Users'
                      : 'Send Email to Selected User'}
                </span>
              </button>
            </form>
          </div>

          {/* Right Column: Replies to Custom Direct Emails Only */}
          <div className="lg:col-span-7 bg-white border border-[#D9E2EC] rounded-[8px] p-6 shadow-2xs">
            <div className="flex items-center justify-between mb-4 pb-3 border-b border-[#D9E2EC]">
              <div>
                <h2 className="text-[18px] font-semibold text-[#172C41]">
                  Direct Email Replies
                </h2>
                <p className="text-[12px] text-[#465E73]">
                  Only shows user replies to custom direct emails (OTP &amp; automated no-reply threads are excluded).
                </p>
              </div>
              <span className="text-[12px] text-[#465E73] sa-tabular shrink-0">
                {emailReplies.length} {pluralize(emailReplies.length, 'reply')}
              </span>
            </div>

            <div className="space-y-3 max-h-[540px] overflow-y-auto pr-1">
              {loadingTab ? (
                <p className="p-6 text-center text-[13px] text-[#465E73]">Loading replies…</p>
              ) : emailReplies.length === 0 ? (
                <div className="p-8 text-center text-[13px] text-[#465E73] rounded-[8px] border border-dashed border-[#D9E2EC] bg-[#F8FAFC]">
                  No replies to custom direct emails yet.
                </div>
              ) : (
                emailReplies.map((reply) => (
                  <div
                    key={reply.id}
                    className="rounded-[8px] border border-[#D9E2EC] bg-[#F8FAFC] p-4 space-y-2"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="text-[13px] font-semibold text-[#172C41] truncate">
                          {reply.sender_name}
                        </span>
                        <span className="text-[12px] text-[#465E73] truncate">
                          ({reply.sender_email})
                        </span>
                      </div>
                      <span className="inline-flex items-center px-2 py-0.5 rounded bg-[#EAF2FA] border border-[#BFDBFE] font-mono text-[11px] font-semibold text-[#175999]">
                        {reply.app_code}
                      </span>
                    </div>
                    <div className="text-[13px] font-medium text-[#172C41]">
                      {reply.subject}
                    </div>
                    <p className="text-[13px] text-[#334155] whitespace-pre-wrap leading-relaxed">
                      {reply.reply_body}
                    </p>
                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-[11px] text-[#465E73]">
                      <span>Received {formatDateTime(reply.received_at)}</span>
                      {reply.auto_reply_sent && (
                        <span className="inline-flex items-center gap-1 text-[#067647] font-medium">
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          Auto-acknowledgement sent with Application Code
                        </span>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </section>
      )}

      {/* Add User Modal */}
      {isAddOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-[#172C41]/40 backdrop-blur-xs">
          <div className="bg-white border border-[#D9E2EC] rounded-[8px] max-w-md w-full p-6 shadow-xl relative">
            <button
              type="button"
              onClick={() => setIsAddOpen(false)}
              aria-label="Close modal"
              className="absolute top-4 right-4 p-1.5 rounded-[6px] text-[#465E73] hover:text-[#172C41] hover:bg-[#F1F6FC] cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
            <h3 className="text-[18px] font-semibold text-[#172C41]">Add user</h3>
            <p className="text-[13px] text-[#465E73] mt-1 mb-4">
              All fields are required to provision a new account.
            </p>
            <form onSubmit={handleCreateUser} className="space-y-3">
              <input
                type="text"
                required
                placeholder="Full name"
                value={newFullName}
                onChange={(e) => setNewFullName(e.target.value)}
                className="w-full h-9 border border-[#D9E2EC] rounded-[8px] px-3 text-[13px] focus:outline-none focus:border-[#175999]"
              />
              <input
                type="text"
                required
                placeholder="Username"
                value={newUsername}
                onChange={(e) => setNewUsername(e.target.value)}
                className="w-full h-9 border border-[#D9E2EC] rounded-[8px] px-3 text-[13px] focus:outline-none focus:border-[#175999]"
              />
              <input
                type="email"
                required
                placeholder="Email address"
                value={newEmail}
                onChange={(e) => setNewEmail(e.target.value)}
                className="w-full h-9 border border-[#D9E2EC] rounded-[8px] px-3 text-[13px] focus:outline-none focus:border-[#175999]"
              />
              <input
                type="tel"
                required
                placeholder="Phone number"
                value={newPhone}
                onChange={(e) => setNewPhone(e.target.value)}
                className="w-full h-9 border border-[#D9E2EC] rounded-[8px] px-3 text-[13px] focus:outline-none focus:border-[#175999]"
              />
              <input
                type="password"
                required
                minLength={6}
                placeholder="Initial password (min 6 characters)"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                className="w-full h-9 border border-[#D9E2EC] rounded-[8px] px-3 text-[13px] focus:outline-none focus:border-[#175999]"
              />
              <select
                value={newRole}
                onChange={(e) => {
                  const nextRole = e.target.value as BackendRole;
                  setNewRole(nextRole);
                  setNewDashboards(
                    nextRole === 'admin' ? ['security-auditor'] : ['command-center']
                  );
                }}
                className="w-full h-9 border border-[#D9E2EC] rounded-[8px] px-3 text-[13px] bg-white focus:outline-none focus:border-[#175999]"
              >
                <option value="operator">Operator</option>
                <option value="analyst">Analyst</option>
                <option value="admin">Security Auditor</option>
                <option value="viewer">Viewer</option>
              </select>
              <div className="rounded-[8px] border border-[#D9E2EC] bg-[#F8FAFC] p-3">
                <div className="text-[12px] font-medium text-[#172C41] mb-2">
                  Dashboard access rights
                </div>
                <div className="flex flex-col gap-2">
                  <label className="flex items-center gap-2 text-[13px] text-[#344054] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={newDashboards.includes('command-center')}
                      onChange={() =>
                        setNewDashboards((prev) => toggleDashboardOption(prev, 'command-center'))
                      }
                      className="w-4 h-4 rounded border-[#D9E2EC] text-[#175999]"
                    />
                    <span>Command Centre</span>
                  </label>
                  <label className="flex items-center gap-2 text-[13px] text-[#344054] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={newDashboards.includes('ai-portal')}
                      onChange={() =>
                        setNewDashboards((prev) => toggleDashboardOption(prev, 'ai-portal'))
                      }
                      className="w-4 h-4 rounded border-[#D9E2EC] text-[#175999]"
                    />
                    <span>AI Investigation Portal</span>
                  </label>
                  <label className="flex items-center gap-2 text-[13px] text-[#344054] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={newDashboards.includes('security-auditor')}
                      onChange={() =>
                        setNewDashboards((prev) =>
                          toggleDashboardOption(prev, 'security-auditor')
                        )
                      }
                      className="w-4 h-4 rounded border-[#D9E2EC] text-[#175999]"
                    />
                    <span>Security Auditor Panel</span>
                  </label>
                </div>
              </div>
              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setIsAddOpen(false)}
                  className="h-9 px-3.5 rounded-[8px] border border-[#D9E2EC] bg-white hover:bg-[#F1F6FC] text-[13px] font-medium text-[#172C41] cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="h-9 px-4 rounded-[8px] bg-[#175999] hover:bg-[#104779] text-white text-[13px] font-medium cursor-pointer"
                >
                  {submitting ? 'Creating...' : 'Create user'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Edit Credentials Modal */}
      {editUser && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-[#172C41]/40 backdrop-blur-xs">
          <div className="bg-white border border-[#D9E2EC] rounded-[8px] max-w-md w-full p-6 shadow-xl relative">
            <button
              type="button"
              onClick={() => setEditUser(null)}
              aria-label="Close modal"
              className="absolute top-4 right-4 p-1.5 rounded-[6px] text-[#465E73] hover:text-[#172C41] hover:bg-[#F1F6FC] cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
            <h3 className="text-[18px] font-semibold text-[#172C41]">
              Edit credentials · @{editUser.username}
            </h3>
            <p className="text-[13px] text-[#465E73] mt-1 mb-4">
              Password changes require a code sent to the current email and sign out all devices.
            </p>
            <form onSubmit={handleUpdateCredentials} className="space-y-3">
              <input
                type="text"
                required
                placeholder="Full name"
                value={editFullName}
                onChange={(e) => setEditFullName(e.target.value)}
                className="w-full h-9 border border-[#D9E2EC] rounded-[8px] px-3 text-[13px]"
              />
              <input
                type="email"
                required
                placeholder="Email address"
                value={editEmail}
                onChange={(e) => setEditEmail(e.target.value)}
                className="w-full h-9 border border-[#D9E2EC] rounded-[8px] px-3 text-[13px]"
              />
              <input
                type="tel"
                required
                placeholder="Phone number"
                value={editPhone}
                onChange={(e) => setEditPhone(e.target.value)}
                className="w-full h-9 border border-[#D9E2EC] rounded-[8px] px-3 text-[13px]"
              />
              <select
                value={editRole}
                onChange={(e) => setEditRole(e.target.value as BackendRole)}
                className="w-full h-9 border border-[#D9E2EC] rounded-[8px] px-3 text-[13px] bg-white"
              >
                <option value="operator">Operator</option>
                <option value="analyst">Analyst</option>
                <option value="admin">Security Auditor</option>
                <option value="viewer">Viewer</option>
              </select>
              <div className="rounded-[8px] border border-[#D9E2EC] bg-[#F8FAFC] p-3">
                <div className="text-[12px] font-medium text-[#172C41] mb-2">
                  Dashboard access rights
                </div>
                <div className="flex flex-col gap-2">
                  <label className="flex items-center gap-2 text-[13px] text-[#344054] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={editDashboards.includes('command-center')}
                      onChange={() =>
                        setEditDashboards((prev) => toggleDashboardOption(prev, 'command-center'))
                      }
                      className="w-4 h-4 rounded border-[#D9E2EC] text-[#175999]"
                    />
                    <span>Command Centre</span>
                  </label>
                  <label className="flex items-center gap-2 text-[13px] text-[#344054] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={editDashboards.includes('ai-portal')}
                      onChange={() =>
                        setEditDashboards((prev) => toggleDashboardOption(prev, 'ai-portal'))
                      }
                      className="w-4 h-4 rounded border-[#D9E2EC] text-[#175999]"
                    />
                    <span>AI Investigation Portal</span>
                  </label>
                  <label className="flex items-center gap-2 text-[13px] text-[#344054] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={editDashboards.includes('security-auditor')}
                      onChange={() =>
                        setEditDashboards((prev) =>
                          toggleDashboardOption(prev, 'security-auditor')
                        )
                      }
                      className="w-4 h-4 rounded border-[#D9E2EC] text-[#175999]"
                    />
                    <span>Security Auditor Panel</span>
                  </label>
                </div>
              </div>
              <div className="relative">
                <Lock className="w-3.5 h-3.5 text-[#465E73] absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="password"
                  minLength={6}
                  placeholder="New password (leave blank to keep current)"
                  value={editPassword}
                  onChange={(e) => setEditPassword(e.target.value)}
                  className="w-full h-9 border border-[#D9E2EC] rounded-[8px] pl-9 pr-3 text-[13px]"
                />
              </div>
              {error && <p role="alert" className="text-xs text-red-700">{error}</p>}
              {editPassword && passwordChallenge && (
                <label className="block text-xs text-slate-700">
                  {passwordHint}
                  <input
                    required inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}"
                    maxLength={6} placeholder="6-digit password change code"
                    value={passwordCode} onChange={(e) => setPasswordCode(e.target.value)}
                    className="w-full h-9 border border-slate-300 rounded-lg px-3 mt-1"
                  />
                  <button type="button" className="mt-2 text-blue-700" onClick={() => {
                    setPasswordChallenge('');
                    setPasswordCode('');
                  }}>Request a new code</button>
                </label>
              )}
              <div className="flex items-center justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setEditUser(null)}
                  className="h-9 px-3.5 rounded-[8px] border border-[#D9E2EC] bg-white hover:bg-[#F1F6FC] text-[13px] font-medium text-[#172C41] cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="h-9 px-4 rounded-[8px] bg-[#175999] hover:bg-[#104779] text-white text-[13px] font-medium cursor-pointer"
                >
                  {submitting ? 'Working…' : editPassword && !passwordChallenge ? 'Send verification code' : 'Save changes'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Block Account Confirmation Modal */}
      {blockTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-[#172C41]/40 backdrop-blur-xs">
          <div className="bg-white border border-[#D9E2EC] rounded-[8px] max-w-md w-full p-6 shadow-xl relative">
            <button
              type="button"
              onClick={() => setBlockTarget(null)}
              aria-label="Close modal"
              className="absolute top-4 right-4 p-1.5 rounded-[6px] text-[#465E73] hover:text-[#172C41] cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
            <h3 className="text-[18px] font-semibold text-[#172C41]">
              Block account · @{blockTarget.username}
            </h3>
            <p className="text-[13px] text-[#465E73] mt-1 mb-4">
              Blocking prevents sign-in until a Security Auditor unlocks the account and sends an email notification.
            </p>
            <form onSubmit={handleBlockUser} className="space-y-3">
              <textarea
                rows={3}
                placeholder="Reason for blocking (optional)"
                value={blockReason}
                onChange={(e) => setBlockReason(e.target.value)}
                className="w-full border border-[#D9E2EC] rounded-[8px] p-3 text-[13px]"
              />
              <div className="flex items-center justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setBlockTarget(null)}
                  className="h-9 px-3.5 rounded-[8px] border border-[#D9E2EC] bg-white hover:bg-[#F1F6FC] text-[13px] font-medium cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="h-9 px-4 rounded-[8px] bg-[#925000] hover:bg-[#93370D] text-white text-[13px] font-medium cursor-pointer"
                >
                  {submitting ? 'Blocking...' : 'Confirm block'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Revoke Access Confirmation Modal */}
      {revokeTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-[#172C41]/40 backdrop-blur-xs">
          <div className="bg-white border border-[#D9E2EC] rounded-[8px] max-w-md w-full p-6 shadow-xl relative">
            <button
              type="button"
              onClick={() => setRevokeTarget(null)}
              aria-label="Close modal"
              className="absolute top-4 right-4 p-1.5 rounded-[6px] text-[#465E73] hover:text-[#172C41] cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
            <h3 className="text-[18px] font-semibold text-[#B42318]">
              Revoke access · @{revokeTarget.username}
            </h3>
            <p className="text-[13px] text-[#465E73] mt-1 mb-4">
              Revoking immediately terminates login privileges, records an audit event, and notifies the user by email.
            </p>
            <form onSubmit={handleRevokeUser} className="space-y-3">
              <textarea
                required
                minLength={3}
                rows={3}
                placeholder="Reason for revocation (required)"
                value={revokeReason}
                onChange={(e) => setRevokeReason(e.target.value)}
                className="w-full border border-[#D9E2EC] rounded-[8px] p-3 text-[13px]"
              />
              <div className="flex items-center justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setRevokeTarget(null)}
                  className="h-9 px-3.5 rounded-[8px] border border-[#D9E2EC] bg-white hover:bg-[#F1F6FC] text-[13px] font-medium cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="h-9 px-4 rounded-[8px] bg-[#B42318] hover:bg-[#912018] text-white text-[13px] font-medium cursor-pointer"
                >
                  {submitting ? 'Revoking...' : 'Confirm revocation'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Review Login Event Modal */}
      {reviewTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-[#172C41]/40 backdrop-blur-xs">
          <div className="bg-white border border-[#D9E2EC] rounded-[8px] max-w-md w-full p-6 shadow-xl relative">
            <button
              type="button"
              onClick={() => setReviewTarget(null)}
              aria-label="Close modal"
              className="absolute top-4 right-4 p-1.5 rounded-[6px] text-[#465E73] hover:text-[#172C41] cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
            <h3 className="text-[18px] font-semibold text-[#172C41]">
              Review sign-in event #{reviewTarget.id}
            </h3>
            <p className="text-[13px] text-[#465E73] mt-1 mb-4">
              Account: @{reviewTarget.username} · IP {reviewTarget.ip_address}
            </p>
            <form onSubmit={handleReviewSubmit} className="space-y-3">
              <select
                value={reviewVerdict}
                onChange={(e) => setReviewVerdict(e.target.value as FalseNegativeStatus)}
                className="w-full h-9 border border-[#D9E2EC] rounded-[8px] px-3 text-[13px] bg-white"
              >
                <option value="suspected">Suspected false negative</option>
                <option value="confirmed_fn">Confirmed false negative</option>
                <option value="confirmed_malicious">Confirmed malicious</option>
                <option value="benign">Benign / false positive</option>
                <option value="none">Unclassified</option>
              </select>

              <label className="flex items-center gap-2 text-[13px] text-[#344054] cursor-pointer">
                <input
                  type="checkbox"
                  checked={reviewMalicious}
                  onChange={(e) => setReviewMalicious(e.target.checked)}
                />
                <span>Flag as malicious attempt</span>
              </label>

              <textarea
                rows={3}
                placeholder="Investigation notes..."
                value={reviewNotes}
                onChange={(e) => setReviewNotes(e.target.value)}
                className="w-full border border-[#D9E2EC] rounded-[8px] p-3 text-[13px]"
              />
              <div className="flex items-center justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setReviewTarget(null)}
                  className="h-9 px-3.5 rounded-[8px] border border-[#D9E2EC] bg-white hover:bg-[#F1F6FC] text-[13px] font-medium cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="h-9 px-4 rounded-[8px] bg-[#175999] hover:bg-[#104779] text-white text-[13px] font-medium cursor-pointer"
                >
                  {submitting ? 'Saving...' : 'Save review'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      <DrishtiLoadingOverlay
        visible={(loading && users.length === 0) || submitting}
        label="Loading Security Auditor..."
      />
    </div>
  );
};
