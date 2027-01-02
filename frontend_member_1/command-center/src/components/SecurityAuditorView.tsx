import { AccountPanel, EventHistory, Pager, ResourceMonitor, stamp } from './AuditorTools';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { getAllowedDashboards, PORTAL_CATALOG, type DashboardPortal } from '../types/auth';
import { DrishtiLoadingOverlay } from './DrishtiLoadingOverlay';
import { AuditorComplaintsPanel } from './AuditorComplaintsPanel';
import { WorkStatusBadge } from './WorkStatusBadge';
import {
  approveSecurityUser,
  blockSecurityUser,
  createSecurityUser,
  deleteBroadcastMessage,
  fetchAdminBroadcastMessages,
  fetchDirectEmailReplies,
  deleteSecurityUser,
  disableUserAuthenticator,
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
  type SecurityAuditSummary,
  type SecurityEmailUsageRecord,
  type SecurityUserRecord,
} from '../services/securityApi';
import {
  AlertTriangle,
  CheckCircle2,
  Lock,
  Mail,
  Phone,
  RefreshCw,
  Search,
  Send,
  ShieldAlert,
  Trash2,
  UserPlus,
  Users, Activity, Fingerprint, UserRoundCheck, Server,
  X,
} from 'lucide-react';

export type AuditorSubTab = 'users' | 'pending' | 'attempts' | 'audit' | 'messages' | 'email' | 'complaints';

interface SecurityAuditorViewProps {
  onOpenAuth: () => void;
  activeTab?: AuditorSubTab;
  onTabChange?: (tab: AuditorSubTab) => void;
  onPendingCountChange?: (count: number) => void;
}

type BackendRole = 'admin' | 'operator' | 'analyst' | 'viewer';

function userPortals(account: SecurityUserRecord): DashboardPortal[] {
  if (account.allowed_dashboards?.length) return account.allowed_dashboards;
  return [account.role === 'admin' ? 'security-auditor' : 'command-center'];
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
    title: 'User management',
    subtitle: 'Select a user to inspect their access, authenticator and sign-in history.',
  },
  pending: {
    title: 'Access requests',
    subtitle: 'Review pending sign-up requests, assign appropriate roles and approve account access.',
  },
  attempts: {
    title: 'Login activity',
    subtitle: 'Search sign-ins, investigate failures and record review decisions.',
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
    subtitle: 'Send email, track daily usage and review replies.',
  },
  complaints: {
    title: 'Complaint management',
    subtitle: 'Review incoming complaints, request information and record resolutions.',
  },
};

function DashboardAccessRights({ selected, onChange }: {
  selected: DashboardPortal[];
  onChange: (next: DashboardPortal[]) => void;
}) {
  return (
    <fieldset className="rounded-[8px] border border-[#D9E2EC] bg-[#F8FAFC] p-3">
      <legend className="text-[12px] font-medium text-[#172C41] px-1">Dashboard access rights</legend>
      <div className="flex flex-col gap-2">
        {Object.values(PORTAL_CATALOG).map(({ id, label }) => {
          const checked = selected.includes(id);
          return (
            <label key={id} className="flex items-center gap-2 text-[13px] text-[#344054] cursor-pointer">
              <input
                type="checkbox"
                checked={checked}
                disabled={checked && selected.length === 1}
                onChange={() => onChange(checked ? selected.filter(item => item !== id) : [...selected, id])}
                className="w-4 h-4 rounded border-[#D9E2EC] text-[#175999]"
              />
              <span>{label}</span>
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}

export const SecurityAuditorView: React.FC<SecurityAuditorViewProps> = ({
  onOpenAuth,
  onTabChange,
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
  const [broadcasts, setBroadcasts] = useState<BroadcastMessageRecord[]>([]);

  // User Management filters
  const [userSearch, setUserSearch] = useState('');
  const [roleFilter, setRoleFilter] = useState<string>('all');
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [openMenuUserId, setOpenMenuUserId] = useState<string | null>(null);
  const menuContainerRef = useRef<HTMLDivElement>(null);

  const [monitor, setMonitor] = useState(false);
  const [selectedId, setSelectedId] = useState('');
  const selected = users.find(u => u.id === selectedId);
  const [historyAccount, setHistoryAccount] = useState<SecurityUserRecord>();
  const [mfa, setMfa] = useState('');
  const [portal, setPortal] = useState('');
  const [page, setPage] = useState(0);
  const [size, setSize] = useState(10);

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
  const [disableTotpTarget, setDisableTotpTarget] = useState<SecurityUserRecord | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<SecurityUserRecord | null>(null);
  const [revokeReason, setRevokeReason] = useState('');
  const [blockTarget, setBlockTarget] = useState<SecurityUserRecord | null>(null);
  const [blockReason, setBlockReason] = useState('');

  // Review Attempt Modal
  const [reviewTarget, setReviewTarget] = useState<LoginAttemptRecord | null>(null);
  const [reviewVerdict, setReviewVerdict] = useState<FalseNegativeStatus>('suspected');
  const [reviewMalicious, setReviewMalicious] = useState(false);
  const [reviewNotes, setReviewNotes] = useState('');

  // Pending Approvals role selection
  const [pendingRights, setPendingRights] = useState<Record<string, DashboardPortal[]>>({});
  function approvalRights(account: SecurityUserRecord): DashboardPortal[] {
    if (pendingRights[account.id]) return pendingRights[account.id];
    return userPortals(account);
  }
  const [pendingRoles, setPendingRoles] = useState<Record<string, BackendRole>>({});

  // Broadcast Messages composer
  const [msgTitle, setMsgTitle] = useState('');
  const [msgBody, setMsgBody] = useState('');
  const [msgSeverity, setMsgSeverity] = useState<BroadcastSeverity>('info');
  const [msgPortal, setMsgPortal] = useState<BroadcastPortal>('all');

  // Compose email
  const [emailMode, setEmailMode] = useState<'all' | 'user'>('all');
  const [emailTargetUserId, setEmailTargetUserId] = useState('');
  const [emailSubject, setEmailSubject] = useState('');
  const [emailBody, setEmailBody] = useState('');
  const [emailSeverity, setEmailSeverity] = useState<BroadcastSeverity>('info');
  const [sendingEmail, setSendingEmail] = useState(false);
  const [emailUsage, setEmailUsage] = useState<SecurityEmailUsageRecord | null>(null);
  const [repliesUnavailable, setRepliesUnavailable] = useState(false);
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
    if (!canReadAudit || (subTab !== 'messages' && subTab !== 'email')) {
      setLoadingTab(false);
      return;
    }
    const controller = new AbortController();
    const { signal } = controller;
    setLoadingTab(true);
    setError(null);
    const loadTab = async () => {
      if (subTab === 'messages') {
        const rows = await fetchAdminBroadcastMessages(signal);
        if (!signal.aborted) setBroadcasts(rows);
      } else if (subTab === 'email') {
        const [usage, replies] = await Promise.allSettled([
          fetchSecurityEmailUsage(signal),
          fetchDirectEmailReplies(100, signal),
        ]);
        if (!signal.aborted) {
          setEmailUsage(usage.status === 'fulfilled' ? usage.value : null);
          setRepliesUnavailable(replies.status === 'rejected');
          setEmailReplies(replies.status === 'fulfilled' ? replies.value : []);
        }
      }
    };
    void loadTab()
      .catch(err => {
        if (signal.aborted) return;
        if (subTab === 'messages') setBroadcasts([]);
        setError(err instanceof Error ? err.message : 'Failed to load tab.');
      })
      .finally(() => { if (!signal.aborted) setLoadingTab(false); });
    return () => controller.abort();
  }, [canReadAudit, subTab, revision]);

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
      if (mfa && (u.totp_enabled == null ? 'unknown' : String(u.totp_enabled)) !== mfa) return false;
      if (portal && !userPortals(u).some(id => id === portal)) return false;
      if (!q) return true;
      return (
        u.full_name.toLowerCase().includes(q) ||
        u.username.toLowerCase().includes(q) ||
        u.email.toLowerCase().includes(q) ||
        (u.phone_number && u.phone_number.toLowerCase().includes(q))
      );
    });
  }, [users, userSearch, roleFilter, statusFilter, mfa, portal]);

  const hasActiveUserFilters =
    userSearch.trim() !== '' || roleFilter !== 'all' || statusFilter !== 'all' || !!mfa || !!portal;

  const clearUserFilters = () => {
    setPage(0); setMfa(''); setPortal('');
    setUserSearch('');
    setRoleFilter('all');
    setStatusFilter('all');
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
    setEditDashboards(userPortals(u));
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

  const handleDisableAuthenticator = async (u: SecurityUserRecord) => {
    setOpenMenuUserId(null);
    setSubmitting(true);
    setError(null);
    try {
      await disableUserAuthenticator(u.id);
      showToast(`Authenticator disabled for @${u.username}.`);
      refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to disable authenticator.');
    } finally {
      setSubmitting(false);
    }
  };

  const requestDisableAuthenticator = (u: SecurityUserRecord) => {
    setOpenMenuUserId(null);
    setSelectedId('');
    setDisableTotpTarget(u);
  };

  const handleDeleteUser = async () => {
    if (!deleteTarget) return;
    setSubmitting(true);
    setError(null);
    try {
      const res = await deleteSecurityUser(deleteTarget.id);
      setDeleteTarget(null);
      showToast(res.message || `Removed @${deleteTarget.username} from database.`);
      refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete user.');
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
    const chosenRole = pendingRoles[u.id] ?? u.role;
    try {
      const res = await approveSecurityUser(u.id, chosenRole, approvalRights(u));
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
  const current = Math.min(page, Math.max(0, Math.ceil(filteredUsers.length / size) - 1));
  const start = current * size;
  const enabled = users.filter(u => u.totp_enabled).length;
  const disabled = users.filter(u => u.totp_enabled === false).length;
  const active = users.filter(u => getAccountStatusKey(u) === 'active').length;
  return (
    <div className="iam space-y-5">
      {monitor && <ResourceMonitor close={() => setMonitor(false)} />}
      {selected && <AccountPanel account={selected} role={roleDisplayLabel(selected.role)}
        status={getAccountStatusKey(selected)} close={() => setSelectedId('')}
        edit={isAdmin ? () => {setSelectedId(''); openEditModal(selected);} : undefined}
        history={() => {setSelectedId('');setHistoryAccount(selected);onTabChange?.('attempts');}}
        disableTotp={isAdmin && selected.totp_enabled ? () => requestDisableAuthenticator(selected) : undefined}
        removeUser={isAdmin && selected.username !== user?.username ? () => {const t = selected; setSelectedId(''); setDeleteTarget(t);} : undefined}/>}
      {/* Clean Page Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <h1 className="text-[26px] sm:text-[28px] font-semibold text-[#172C41] leading-tight">
            {headerMeta.title}
          </h1>
          <p className="text-[14px] text-[#465E73] mt-1">{headerMeta.subtitle}</p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          {isAdmin && <button className="iam-monitor" onClick={() => setMonitor(true)}><Server size={16}/>Resource monitoring</button>}
          <button
            type="button"
            onClick={refresh}
            disabled={loading || loadingTab}
            className="h-9 inline-flex items-center gap-2 px-3.5 rounded-[8px] border border-[#D9E2EC] bg-white hover:bg-[#F1F6FC] text-[13px] font-medium text-[#172C41] transition-colors duration-150 cursor-pointer disabled:opacity-60 focus:outline-none focus-visible:ring-2 focus-visible:ring-[#175999]/40"
          >
            <RefreshCw className={`w-4 h-4 text-[#465E73] ${loading || loadingTab ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
          {isAdmin && subTab === 'users' && (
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

      {subTab === 'users' && <section className="iam-metrics" aria-label="Access overview">
        <button onClick={clearUserFilters}><Users/><span>Registered users</span><b>{users.length}</b><small>{active} active</small></button>
        <button onClick={()=>{clearUserFilters();setMfa('false');}}><Fingerprint/><span>Authenticator disabled</span><b>{disabled}</b><small>{enabled} enabled · View disabled</small></button>
        <button onClick={()=>onTabChange?.('pending')}><UserRoundCheck/><span>Access requests</span><b>{pendingUsers.length}</b><small>Awaiting approval</small></button>
        <button onClick={()=>{setHistoryAccount(undefined);onTabChange?.('attempts');}}><Activity/><span>Failed or blocked sign-ins</span><b>{summary?.failed_attempts ?? '—'}</b><small>{summary ? summary.malicious_attempts + ' flagged across all sign-ins' : 'All time'}</small></button>
      </section>}

      {/* TAB 1: User Management */}
      {subTab === 'users' && (
        <section className="bg-white border border-[#D9E2EC] rounded-[8px] shadow-2xs">
          {/* Toolbar */}
          <div className="iam-directory-tools">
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
                  onChange={(e) => { setPage(0); setUserSearch(e.target.value); }}
                  placeholder="Search users"
                  aria-label="Search users"
                  className="w-full h-9 pl-9 pr-3 rounded-[8px] border border-[#D9E2EC] bg-white text-[13px] text-[#172C41] placeholder:text-[#465E73] focus:outline-none focus:border-[#175999] focus:ring-2 focus:ring-[#175999]/15 transition-all duration-150"
                />
              </div>

              <select
                value={roleFilter}
                onChange={(e) => { setPage(0); setRoleFilter(e.target.value); }}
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
                onChange={(e) => { setPage(0); setStatusFilter(e.target.value); }}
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

              <select aria-label="Filter by authenticator" value={mfa} onChange={e=>{setPage(0);setMfa(e.target.value);}}>
                <option value="">All authenticators</option><option value="true">Enabled</option><option value="false">Disabled</option><option value="unknown">Unknown</option>
              </select>
              <select aria-label="Filter by portal" value={portal} onChange={e=>{setPage(0);setPortal(e.target.value);}}>
                <option value="">All portals</option>{Object.values(PORTAL_CATALOG).map(p=><option key={p.id} value={p.id}>{p.badgeLabel}</option>)}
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
          <div className="iam-directory overflow-x-auto lg:overflow-visible" ref={menuContainerRef}>
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="bg-[#E8EFF7] border-b border-[#D9E2EC] text-[13px] font-semibold text-[#10365B]">
                  <th className="py-3 px-5">User</th>
                  <th className="py-3 px-4">Role &amp; portals</th>
                  <th className="py-3 px-4">Contact details</th>
                  <th className="py-3 px-4">Last sign-in (IST)</th>
                  <th scope="col" className="py-3 px-4">Authenticator</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-5 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#D9E2EC] text-[13px]">
                {filteredUsers.length === 0 ? (
                  <tr>
                    <td colSpan={7} className="py-12 px-5 text-center text-[#465E73]">
                      {hasActiveUserFilters
                        ? 'No users match the selected filters.'
                        : 'No registered users found.'}
                    </td>
                  </tr>
                ) : (
                  filteredUsers.slice(start,start+size).map((u) => {
                    const statusKey = getAccountStatusKey(u);
                    const isSelf = u.username === user?.username;
                    return (
                      <tr
                        key={u.id}
                        onClick={e=>{if (!(e.target as HTMLElement).closest('button, a, input, select, [role=menu]')) setSelectedId(u.id);}}
                        className="iam-user"
                      >
                        {/* User */}
                        <td className="py-3.5 px-5">
                          <div className="flex items-center gap-3 min-w-[180px]">
                            <div className="w-9 h-9 rounded-full bg-[#EAF2FA] border border-[#DBEAFE] text-[#175999] text-[12px] font-semibold flex items-center justify-center shrink-0">
                              {getUserInitials(u.full_name, u.username)}
                            </div>
                            <div className="min-w-0">
                              <button className="iam-name" onClick={()=>setSelectedId(u.id)}>{u.full_name}</button>
                              {u.username !== u.email && <small>@{u.username}</small>}
                            </div>
                          </div>
                        </td>

                        <td><strong>{roleDisplayLabel(u.role)}</strong>
                          <small>{userPortals(u)
                            .map(id=>PORTAL_CATALOG[id]?.badgeLabel ?? id).join(' · ')}</small>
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
                            {u.last_signed_in_at ? stamp(u.last_signed_in_at) : 'Never'}
                          </div>
                          {u.last_signed_in_ip && (
                            <div className="font-mono text-[12px] text-[#465E73] mt-0.5">
                              {u.last_signed_in_ip}
                            </div>
                          )}
                        </td>

                        <td className="py-3.5 px-4">
                          {u.totp_enabled === true ? (
                            <span className="inline-flex rounded-full border border-[#ABEFC6] bg-[#ECFDF3] px-2.5 py-0.5 text-[12px] font-medium text-[#087443]">
                              Enabled
                            </span>
                          ) : u.totp_enabled === false ? (
                            <span className="inline-flex rounded-full border border-[#FEDF89] bg-[#FFFAEB] px-2.5 py-0.5 text-[12px] font-medium text-[#925000]">
                              Disabled
                            </span>
                          ) : (
                            <span className="text-[12px] text-[#465E73]">Unknown</span>
                          )}
                        </td>

                        <td>
                          <div className="flex flex-col items-start gap-1">
                            <strong title={u.locked_reason || u.revoked_reason || undefined}>
                              {statusKey === 'pending' ? 'Pending approval' : statusKey === 'cooldown' ? 'Cooldown' : statusKey[0].toUpperCase()+statusKey.slice(1)}
                            </strong>
                            <WorkStatusBadge status={u.availability_status} size="sm" className="iam-duty"/>
                          </div>
                        </td>

                        {/* Actions */}
                        <td className="py-3.5 px-5 text-right whitespace-nowrap">
                          {isAdmin ? (
                            <div className="iam-row-actions">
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
                                className="h-8 px-2 inline-flex items-center justify-center rounded-[6px] border border-[#D9E2EC] bg-white hover:bg-[#F1F6FC] text-[#465E73] transition-colors duration-150 cursor-pointer"
                              >
                                Actions
                              </button>

                              {openMenuUserId === u.id && (
                                <div className="iam-inline-options">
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
                                  {u.totp_enabled && (
                                    <button
                                      type="button"
                                      onClick={() => requestDisableAuthenticator(u)}
                                      className="w-full px-3.5 py-2 text-[13px] text-[#925000] hover:bg-[#FFFAEB] font-medium text-left cursor-pointer"
                                    >
                                      Disable authenticator…
                                    </button>
                                  )}
                                  {!isSelf && (
                                    <button
                                      type="button"
                                      onClick={() => {
                                        setOpenMenuUserId(null);
                                        setDeleteTarget(u);
                                      }}
                                      className="w-full px-3.5 py-2 text-[13px] text-[#B42318] hover:bg-[#FEF3F2] font-semibold text-left border-t border-[#E2E8F0] cursor-pointer"
                                    >
                                      Remove from database
                                    </button>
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
          <Pager page={current} size={size} more={start+size<filteredUsers.length}
            count={Math.min(size,filteredUsers.length-start)} change={(p,n)=>{setPage(p);setSize(n);}}/>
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
              Check the role and portal permissions before approval.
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
                  className="iam-request"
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
                          Requested role · {roleDisplayLabel(pu.role)}
                        </span>
                      </div>
                      <div className="text-[13px] text-[#465E73] mt-1">
                        {pu.email}
                        {pu.phone_number ? ` · ${pu.phone_number}` : ''} · Requested{' '}
                        {stamp(pu.created_at)} IST
                      </div>
                    </div>
                  </div>

                  {isAdmin && <DashboardAccessRights selected={approvalRights(pu)}
                    onChange={rights => setPendingRights(old => ({...old, [pu.id]:rights}))}/>}
                  {isAdmin && (
                    <div className="flex flex-wrap items-center gap-2.5">
                      <select
                        aria-label={`Assign role for ${pu.email}`}
                        value={pendingRoles[pu.id] ?? pu.role}
                        onChange={e => {
                          const role = e.target.value as BackendRole;
                          setPendingRoles(prev => ({...prev, [pu.id]:role}));
                          setPendingRights(prev => ({...prev, [pu.id]: [role === 'admin' ? 'security-auditor' : role === 'analyst' ? 'ai-portal' : 'command-center']}));
                        }}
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

      {subTab === 'attempts' && summary && <div className="iam-totals">
        <span>All accounts · All time</span><strong>{summary.total_attempts} attempts</strong>
        <span>{summary.failed_attempts} failed or blocked</span>
        <span>{summary.malicious_attempts} flagged malicious</span>
        <span>False negatives · {summary.suspected_false_negatives} suspected, {summary.confirmed_false_negatives} confirmed</span>
      </div>}
      {(subTab === 'attempts' || subTab === 'audit') && (
        <EventHistory key={subTab} audit={subTab==='audit'} revision={revision}
          account={subTab==='attempts'?historyAccount:undefined} clearAccount={()=>setHistoryAccount(undefined)} review={openReviewModal}/>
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
                      Sent by {b.sender_sub} · {stamp(b.created_at)} IST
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
                Compose email
              </h2>
              <p className="text-[13px] text-[#465E73]">
                Choose one recipient or all approved users. Replies are tracked by application code.
              </p>
            </div>

            {!loadingTab && !emailUsage && (
              <p role="alert">Email quota unavailable. Select Refresh to try again.</p>
            )}
            {emailUsage && (
              <div className="rounded-[8px] border border-[#D9E2EC] bg-[#F8FAFC] p-3 space-y-2">
                <div className="flex items-center justify-between text-[12px]">
                  <span className="font-semibold text-[#172C41]">
                    Daily email usage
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
                    Complaints: {emailUsage.breakdown.complaint ?? 0} · OTP: {emailUsage.breakdown.otp ?? 0} · Reset: {emailUsage.breakdown.password_reset ?? 0} · Portals: {emailUsage.breakdown.portal_access ?? 0} · Status: {emailUsage.breakdown.account_status ?? 0} · Direct: {emailUsage.breakdown.auditor_email ?? 0}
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
                  Email replies
                </h2>
                <p className="text-[12px] text-[#465E73]">
                  Only shows user replies to custom direct emails (OTP &amp; automated no-reply threads are excluded).
                </p>
              </div>
              <span className="text-[12px] text-[#465E73] sa-tabular shrink-0">
                {!loadingTab && !repliesUnavailable && `${emailReplies.length} ${pluralize(emailReplies.length, 'reply')}`}
              </span>
            </div>

            <div className="space-y-3 max-h-[540px] overflow-y-auto pr-1">
              {loadingTab ? (
                <p className="p-6 text-center text-[13px] text-[#465E73]">Loading replies…</p>
              ) : repliesUnavailable ? (
                <p role="alert">Could not load replies. Select Refresh to try again.</p>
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
                      <span>Received {stamp(reply.received_at)} IST</span>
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

      {subTab === 'complaints' && <AuditorComplaintsPanel revision={revision} />}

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
              <DashboardAccessRights selected={newDashboards} onChange={setNewDashboards} />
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
        <dialog className="iam-credentials" aria-labelledby="credential-title" ref={node => { if (node && !node.open) node.showModal(); }} onCancel={() => setEditUser(null)}>
          <div className="bg-white border border-[#D9E2EC] rounded-[8px] w-full p-6 shadow-xl relative">
            <button
              type="button"
              onClick={() => setEditUser(null)}
              aria-label="Close modal"
              className="absolute top-4 right-4 p-1.5 rounded-[6px] text-[#465E73] hover:text-[#172C41] hover:bg-[#F1F6FC] cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
            <h3 id="credential-title" className="text-[18px] font-semibold text-[#172C41]">
              Edit credentials
            </h3>
            <p className="text-[13px] text-[#465E73] mt-1 mb-4">
              <strong>@{editUser.username}</strong> · Password changes require a code sent to the current email and sign out all devices.
            </p>
            <form onSubmit={handleUpdateCredentials} className="space-y-3">
              <label htmlFor="credential-name">Full name</label>
              <input id="credential-name"
                type="text"
                required
                placeholder="Full name"
                value={editFullName}
                onChange={(e) => setEditFullName(e.target.value)}
                className="w-full h-9 border border-[#D9E2EC] rounded-[8px] px-3 text-[13px]"
              />
              <label htmlFor="credential-email">Email address</label>
              <input id="credential-email"
                type="email"
                required
                placeholder="Email address"
                value={editEmail}
                onChange={(e) => setEditEmail(e.target.value)}
                className="w-full h-9 border border-[#D9E2EC] rounded-[8px] px-3 text-[13px]"
              />
              <label htmlFor="credential-phone">Phone number</label>
              <input id="credential-phone"
                type="tel"
                required
                placeholder="Phone number"
                value={editPhone}
                onChange={(e) => setEditPhone(e.target.value)}
                className="w-full h-9 border border-[#D9E2EC] rounded-[8px] px-3 text-[13px]"
              />
              <label htmlFor="credential-role">Account role</label>
              <select id="credential-role"
                value={editRole}
                onChange={(e) => setEditRole(e.target.value as BackendRole)}
                className="w-full h-9 border border-[#D9E2EC] rounded-[8px] px-3 text-[13px] bg-white"
              >
                <option value="operator">Operator</option>
                <option value="analyst">Analyst</option>
                <option value="admin">Security Auditor</option>
                <option value="viewer">Viewer</option>
              </select>
              <DashboardAccessRights selected={editDashboards} onChange={setEditDashboards} />
              <label htmlFor="credential-password">New password (optional)</label>
              <div className="relative">
                <Lock className="w-3.5 h-3.5 text-[#465E73] absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  id="credential-password" type="password" autoComplete="new-password"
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
        </dialog>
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


      {/* Permanent User Deletion Confirmation Modal */}
      {deleteTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-[#172C41]/40 backdrop-blur-xs">
          <div className="bg-white border border-[#D9E2EC] rounded-[8px] max-w-md w-full p-6 shadow-xl relative">
            <button
              type="button"
              onClick={() => setDeleteTarget(null)}
              aria-label="Close modal"
              className="absolute top-4 right-4 p-1.5 rounded-[6px] text-[#465E73] hover:text-[#172C41] cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
            <h3 className="text-[18px] font-semibold text-[#B42318]">
              Remove user · @{deleteTarget.username}
            </h3>
            <p className="text-[13px] text-[#465E73] mt-1 mb-4">
              This permanently removes <strong>{deleteTarget.full_name}</strong> ({deleteTarget.email}) and their active sessions, OTP challenges, and complaints from the database. This action cannot be undone.
            </p>
            <div className="flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setDeleteTarget(null)}
                className="h-9 px-3.5 rounded-[8px] border border-[#D9E2EC] bg-white hover:bg-[#F1F6FC] text-[13px] font-medium cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={submitting}
                onClick={() => void handleDeleteUser()}
                className="h-9 px-4 rounded-[8px] bg-[#B42318] hover:bg-[#912018] text-white text-[13px] font-medium cursor-pointer"
              >
                {submitting ? 'Removing...' : 'Delete permanently'}
              </button>
            </div>
          </div>
        </div>
      )}

      {disableTotpTarget && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-[#172C41]/40 backdrop-blur-xs">
          <div className="bg-white border border-[#D9E2EC] rounded-[10px] max-w-md w-full p-6 shadow-xl relative">
            <button
              type="button"
              onClick={() => setDisableTotpTarget(null)}
              aria-label="Close authenticator confirmation"
              className="absolute top-4 right-4 p-1.5 rounded-[6px] text-[#465E73] hover:text-[#172C41] cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
            <div className="iam-confirm-icon iam-confirm-icon-warning"><Fingerprint className="w-5 h-5" /></div>
            <h3 className="text-[18px] font-semibold text-[#172C41] mt-3">Disable authenticator?</h3>
            <p className="text-[13px] text-[#465E73] mt-1 mb-4">
              This removes app-based verification for <strong>{disableTotpTarget.full_name}</strong> (@{disableTotpTarget.username}). They can continue signing in with the email OTP challenge and enroll a new authenticator later.
            </p>
            <div className="flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setDisableTotpTarget(null)}
                className="h-9 px-3.5 rounded-[8px] border border-[#D9E2EC] bg-white hover:bg-[#F1F6FC] text-[13px] font-medium cursor-pointer"
              >
                Keep enabled
              </button>
              <button
                type="button"
                disabled={submitting}
                onClick={() => {
                  const target = disableTotpTarget;
                  setDisableTotpTarget(null);
                  void handleDisableAuthenticator(target);
                }}
                className="h-9 px-4 rounded-[8px] bg-[#925000] hover:bg-[#754000] text-white text-[13px] font-medium cursor-pointer"
              >
                {submitting ? 'Disabling…' : 'Disable authenticator'}
              </button>
            </div>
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
              {reviewTarget.username} · {reviewTarget.ip_address} · {stamp(reviewTarget.created_at)} IST
              <span className="block mt-2 break-words">{reviewTarget.user_agent}</span>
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
        portal="security-auditor"
        compact={submitting}
        label={submitting ? "Processing your request…" : "Loading accounts and access rights…"}
      />
    </div>
  );
};
