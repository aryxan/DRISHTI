import { APP_CONFIG, getAuthToken } from '../config/env';
import type { DashboardPortal, UserRole } from '../types/auth';

export interface SecurityUserRecord {
  id: string;
  username: string;
  full_name: string;
  email: string;
  phone_number: string;
  role: 'admin' | 'operator' | 'analyst' | 'viewer';
  allowed_dashboards?: DashboardPortal[];
  is_revoked: boolean;
  revoked_at: string | null;
  revoked_by: string | null;
  revoked_reason: string | null;
  approval_status: 'pending' | 'approved' | 'rejected' | string;
  approved_by: string | null;
  approved_at: string | null;
  last_signed_in_at: string | null;
  last_signed_in_ip: string | null;
  failed_attempts_count: number;
  cooldown_until: string | null;
  is_locked: boolean;
  locked_at: string | null;
  locked_reason: string | null;
  availability_status: 'at_work' | 'away' | 'holiday' | string;
  department?: string | null;
  location?: string | null;
  bio?: string | null;
  totp_enabled?: boolean;
  created_at: string;
  updated_at: string;
}

export interface AuthLoginChallengeResponse {
  status: 'otp_required' | 'authenticated';
  challenge_id?: string | null;
  username: string;
  role: 'admin' | 'operator' | 'analyst' | 'viewer';
  delivery_target?: string | null;
  expires_in_sec: number;
  dev_otp?: string | null;
  auth_method?: 'email_otp' | 'totp';
  fallback_available?: boolean;
  access_token?: string | null;
  token_type?: 'bearer';
  expires_at?: string | null;
  user?: SecurityUserRecord | null;
  session_id?: string;
  trusted_device_token?: string | null;
}

export interface AuthVerifyOtpResponse {
  access_token: string;
  token_type: 'bearer';
  expires_at: string;
  user: SecurityUserRecord;
  session_id?: string;
  trusted_device_token?: string | null;
}

export interface SecurityAuditSummary {
  total_users: number;
  active_users: number;
  revoked_users: number;
  total_attempts: number;
  failed_attempts: number;
  malicious_attempts: number;
  suspected_false_negatives: number;
  confirmed_false_negatives: number;
}

export type FalseNegativeStatus =
  | 'none'
  | 'suspected'
  | 'confirmed_fn'
  | 'confirmed_malicious'
  | 'benign';

export interface LoginAttemptRecord {
  id: number;
  username: string;
  user_id: string | null;
  ip_address: string;
  user_agent: string;
  stage: string;
  outcome: 'success' | 'failed' | 'blocked' | string;
  failure_reason: string | null;
  severity: 'low' | 'medium' | 'high' | 'critical' | string;
  is_malicious: boolean;
  false_negative_status: FalseNegativeStatus;
  auditor_notes: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  created_at: string;
}

export interface SecurityAuditLogRecord {
  id: number;
  actor_sub: string;
  actor_role: string;
  action: string;
  resource_type: string;
  resource_id: string;
  outcome: string;
  details_json: Record<string, unknown>;
  created_at: string;
}

export interface CreateSecurityUserPayload {
  username: string;
  full_name: string;
  email: string;
  phone_number: string;
  password: string;
  role: 'admin' | 'operator' | 'analyst' | 'viewer';
  allowed_dashboards?: DashboardPortal[];
}

export interface UpdateSecurityUserCredentialsPayload {
  full_name?: string;
  email?: string;
  phone_number?: string;
  role?: 'admin' | 'operator' | 'analyst' | 'viewer';
  allowed_dashboards?: DashboardPortal[];
  password?: string;
  challenge_id?: string;
  otp_code?: string;
}

export function mapBackendRoleToFrontend(role: string): UserRole {
  const upper = role.trim().toUpperCase();
  if (upper === 'ADMIN' || upper === 'OPERATOR' || upper === 'ANALYST' || upper === 'VIEWER') {
    return upper;
  }
  return 'OPERATOR';
}

// Older APIs do not advertise optional routes. Keep probing them as before.
let dashboardReads: Set<string> | undefined;
export function supportsDashboardRead(path: string): boolean {
  return dashboardReads?.has(path) ?? true;
}

async function parseJsonOrThrow<T>(res: Response): Promise<T> {
  const text = await res.text();
  let data: Record<string, unknown> | null = null;
  if (text) {
    try {
      data = JSON.parse(text) as Record<string, unknown>;
    } catch {
      data = null;
    }
  }
  if (!res.ok) {
    const detail =
      (data && typeof data.detail === 'string' && data.detail) ||
      (data && Array.isArray(data.detail) && data.detail[0]?.msg) ||
      `Request failed with HTTP ${res.status}`;
    throw new Error(String(detail));
  }
  const routes = res.headers.get('X-Dashboard-Reads');
  if (routes !== null) dashboardReads = new Set(routes.split(',').map(path => path.trim()));
  return (data as unknown) as T;
}

function authHeaders(extra?: Record<string, string>): Record<string, string> {
  const token = getAuthToken();
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...extra,
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  return headers;
}

export async function fetchBootstrapStatus(): Promise<{ needs_bootstrap: boolean }> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/auth/bootstrap-status`);
  return parseJsonOrThrow<{ needs_bootstrap: boolean }>(res);
}

export async function bootstrapFirstAdmin(
  payload: Omit<CreateSecurityUserPayload, 'role'>
): Promise<SecurityUserRecord> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/auth/bootstrap`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...payload, role: 'admin' }),
  });
  return parseJsonOrThrow<SecurityUserRecord>(res);
}

export interface AuthSignupResponse {
  status: 'pending_approval';
  message: string;
  challenge_id: string;
  delivery_target: string;
  dev_otp?: string | null;
  user: SecurityUserRecord;
}

export interface SecurityUserApprovalResponse {
  user: SecurityUserRecord;
  email_sent: boolean;
  email_error?: string | null;
}

export async function signupUser(payload: {
  full_name: string;
  email: string;
  phone_number?: string;
  password: string;
  role: 'operator' | 'analyst';
  username?: string;
}): Promise<AuthSignupResponse> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/auth/signup`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<AuthSignupResponse>(res);
}

export async function verifySignupOtp(
  challengeId: string,
  otpCode: string
): Promise<{ status: string; message: string }> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/auth/verify-signup-otp`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ challenge_id: challengeId, otp_code: otpCode }),
  });
  return parseJsonOrThrow<{ status: string; message: string }>(res);
}

export async function approveSecurityUser(
  userId: string,
  role?: 'admin' | 'operator' | 'analyst' | 'viewer',
  allowed_dashboards?: DashboardPortal[]
): Promise<SecurityUserApprovalResponse> {
  const res = await fetch(
    `${APP_CONFIG.apiBaseUrl}/api/v1/security/users/${encodeURIComponent(userId)}/approve`,
    {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify({ role, allowed_dashboards }),
    }
  );
  return parseJsonOrThrow<SecurityUserApprovalResponse>(res);
}

export async function rejectSecurityUser(
  userId: string,
  reason?: string
): Promise<SecurityUserApprovalResponse> {
  const res = await fetch(
    `${APP_CONFIG.apiBaseUrl}/api/v1/security/users/${encodeURIComponent(userId)}/reject`,
    {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify({ reason: reason || 'Registration rejected by Security Auditor' }),
    }
  );
  return parseJsonOrThrow<SecurityUserApprovalResponse>(res);
}

const TRUSTED_DEVICES_KEY = 'drishti_trusted_devices';
const TRUSTED_DEVICE_TTL_MS = 3 * 24 * 60 * 60 * 1000;

interface StoredTrustedDevice {
  token: string;
  savedAt: number;
}

export function getTrustedDeviceToken(identifier: string): string | null {
  if (typeof window === 'undefined') return null;
  const key = identifier.trim().toLowerCase();
  if (!key) return null;
  try {
    const raw = window.localStorage.getItem(TRUSTED_DEVICES_KEY);
    if (!raw) return null;
    const map = JSON.parse(raw) as Record<string, StoredTrustedDevice>;
    const entry = map[key];
    if (!entry?.token) return null;
    if (Date.now() - entry.savedAt >= TRUSTED_DEVICE_TTL_MS) {
      delete map[key];
      window.localStorage.setItem(TRUSTED_DEVICES_KEY, JSON.stringify(map));
      return null;
    }
    return entry.token;
  } catch {
    return null;
  }
}

export function saveTrustedDeviceToken(identifiers: Array<string | undefined | null>, token: string): void {
  if (typeof window === 'undefined' || !token) return;
  try {
    const raw = window.localStorage.getItem(TRUSTED_DEVICES_KEY);
    const map: Record<string, StoredTrustedDevice> = raw ? JSON.parse(raw) : {};
    const now = Date.now();
    for (const id of identifiers) {
      const key = (id || '').trim().toLowerCase();
      if (key) {
        map[key] = { token, savedAt: now };
      }
    }
    window.localStorage.setItem(TRUSTED_DEVICES_KEY, JSON.stringify(map));
  } catch {
    // ignore storage errors
  }
}

export async function loginWithCredentials(
  username: string,
  password: string,
  trustedDeviceToken?: string | null
): Promise<AuthLoginChallengeResponse> {
  const sendLogin = (includeTrusted: boolean) =>
    fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/auth/login`, {
      credentials: 'include',
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        username: username.trim(),
        password,
        ...(includeTrusted && trustedDeviceToken
          ? { trusted_device_token: trustedDeviceToken }
          : {}),
      }),
    });

  let res = await sendLogin(Boolean(trustedDeviceToken));
  if (trustedDeviceToken && res.status === 422) {
    const text = await res.clone().text().catch(() => '');
    if (text.includes('Extra inputs are not permitted')) {
      res = await sendLogin(false);
    }
  }
  return parseJsonOrThrow<AuthLoginChallengeResponse>(res);
}

export async function requestPasswordReset(
  identifier: string
): Promise<AuthLoginChallengeResponse> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/auth/forgot-password`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ identifier: identifier.trim() }),
  });
  return parseJsonOrThrow<AuthLoginChallengeResponse>(res);
}

export async function confirmPasswordReset(
  challengeId: string,
  otpCode: string,
  newPassword: string
): Promise<{ status: string; message: string }> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/auth/reset-password`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      challenge_id: challengeId,
      otp_code: otpCode,
      new_password: newPassword,
    }),
  });
  return parseJsonOrThrow<{ status: string; message: string }>(res);
}

export async function resendOtpChallenge(
  challengeId: string
): Promise<AuthLoginChallengeResponse> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/auth/resend-otp`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ challenge_id: challengeId }),
  });
  return parseJsonOrThrow<AuthLoginChallengeResponse>(res);
}

export async function verifyOtpChallenge(
  challengeId: string,
  otpCode: string,
  rememberDevice = false
): Promise<AuthVerifyOtpResponse> {
  const sendVerify = (includeRemember: boolean) =>
    fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/auth/verify-otp`, {
      credentials: 'include',
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        challenge_id: challengeId,
        otp_code: otpCode,
        ...(includeRemember ? { remember_device: true } : {}),
      }),
    });

  let res = await sendVerify(rememberDevice);
  if (rememberDevice && res.status === 422) {
    const text = await res.clone().text().catch(() => '');
    if (text.includes('Extra inputs are not permitted')) {
      res = await sendVerify(false);
    }
  }
  return parseJsonOrThrow<AuthVerifyOtpResponse>(res);
}

export async function restoreSession(id: string): Promise<AuthVerifyOtpResponse | null> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/auth/session`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ session_id: id }),
    signal: AbortSignal.timeout(20000),
  });
  if (res.status === 401) return null;
  return parseJsonOrThrow<AuthVerifyOtpResponse>(res);
}

export async function checkSession(): Promise<SecurityUserRecord | null> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/auth/me`, {
    headers: authHeaders(),
    signal: AbortSignal.timeout(20000),
  });
  if (res.status === 401 || res.status === 403) return null;
  return parseJsonOrThrow<SecurityUserRecord>(res);
}

export function endSession() {
  return fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/auth/logout`, {
    method: 'POST', credentials: 'include', headers: authHeaders(), keepalive: true,
  });
}

export async function requestPasswordChangeOtp(userId: string) {
  const res = await fetch(
    `${APP_CONFIG.apiBaseUrl}/api/v1/security/users/${encodeURIComponent(userId)}/password-otp`,
    { method: 'POST', headers: authHeaders() }
  );
  return parseJsonOrThrow<AuthLoginChallengeResponse>(res);
}

export async function fetchMyProfile(): Promise<SecurityUserRecord> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/auth/me`, {
    headers: authHeaders(),
  });
  return parseJsonOrThrow<SecurityUserRecord>(res);
}

export async function updateMyProfile(payload: {
  full_name?: string;
  phone_number?: string;
  department?: string;
  location?: string;
  bio?: string;
  availability_status?: 'at_work' | 'away' | 'holiday';
}): Promise<SecurityUserRecord> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/auth/profile`, {
    method: 'PATCH',
    headers: authHeaders(),
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<SecurityUserRecord>(res);
}

export async function fetchSecuritySummary(signal?: AbortSignal): Promise<SecurityAuditSummary> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/security/summary`, {
    headers: authHeaders(),
    signal,
  });
  return parseJsonOrThrow<SecurityAuditSummary>(res);
}

export async function fetchSecurityUsers(signal?: AbortSignal): Promise<SecurityUserRecord[]> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/security/users`, {
    headers: authHeaders(),
    signal,
  });
  return parseJsonOrThrow<SecurityUserRecord[]>(res);
}

export async function createSecurityUser(
  payload: CreateSecurityUserPayload
): Promise<SecurityUserRecord> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/security/users`, {
    method: 'POST',
    headers: authHeaders(),
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<SecurityUserRecord>(res);
}

export async function updateSecurityUserCredentials(
  userId: string,
  payload: UpdateSecurityUserCredentialsPayload
): Promise<SecurityUserRecord> {
  const res = await fetch(
    `${APP_CONFIG.apiBaseUrl}/api/v1/security/users/${encodeURIComponent(userId)}/credentials`,
    {
      method: 'PATCH',
      headers: authHeaders(),
      body: JSON.stringify(payload),
    }
  );
  return parseJsonOrThrow<SecurityUserRecord>(res);
}

export async function revokeSecurityUser(
  userId: string,
  reason: string
): Promise<SecurityUserRecord> {
  const res = await fetch(
    `${APP_CONFIG.apiBaseUrl}/api/v1/security/users/${encodeURIComponent(userId)}/revoke`,
    {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify({ reason }),
    }
  );
  return parseJsonOrThrow<SecurityUserRecord>(res);
}

export async function restoreSecurityUser(userId: string): Promise<SecurityUserRecord> {
  const res = await fetch(
    `${APP_CONFIG.apiBaseUrl}/api/v1/security/users/${encodeURIComponent(userId)}/restore`,
    {
      method: 'POST',
      headers: authHeaders(),
    }
  );
  return parseJsonOrThrow<SecurityUserRecord>(res);
}

export async function disableUserAuthenticator(userId: string): Promise<SecurityUserRecord> {
  const res = await fetch(
    `${APP_CONFIG.apiBaseUrl}/api/v1/security/users/${encodeURIComponent(userId)}/disable-authenticator`,
    {
      method: 'POST',
      headers: authHeaders(),
    }
  );
  return parseJsonOrThrow<SecurityUserRecord>(res);
}

export async function deleteSecurityUser(
  userId: string
): Promise<{ status: string; message: string }> {
  const res = await fetch(
    `${APP_CONFIG.apiBaseUrl}/api/v1/security/users/${encodeURIComponent(userId)}`,
    {
      method: 'DELETE',
      headers: authHeaders(),
    }
  );
  return parseJsonOrThrow<{ status: string; message: string }>(res);
}

export async function unlockSecurityUser(
  userId: string
): Promise<SecurityUserApprovalResponse> {
  const res = await fetch(
    `${APP_CONFIG.apiBaseUrl}/api/v1/security/users/${encodeURIComponent(userId)}/unlock`,
    {
      method: 'POST',
      headers: authHeaders(),
    }
  );
  return parseJsonOrThrow<SecurityUserApprovalResponse>(res);
}

export async function blockSecurityUser(
  userId: string,
  reason?: string
): Promise<SecurityUserApprovalResponse> {
  const res = await fetch(
    `${APP_CONFIG.apiBaseUrl}/api/v1/security/users/${encodeURIComponent(userId)}/block`,
    {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify({ reason: reason || 'Blocked by Security Auditor' }),
    }
  );
  return parseJsonOrThrow<SecurityUserApprovalResponse>(res);
}

export interface ResourceSnapshot {
  sampled_at: string;
  uptime_seconds: number;
  cpu_seconds: number;
  resident_bytes: number | null;
  memory_bytes: number | null;
  memory_limit_bytes: number | null;
  database: string;
  query_ms: number;
  unexpired_sessions: number;
  cached_cameras: number;
  frame_bytes: number;
}

interface SecurityReads {
  resources: ResourceSnapshot;
  attempts: LoginAttemptRecord[];
  'audit-logs': SecurityAuditLogRecord[];
}

export async function securityRead<K extends keyof SecurityReads>(
  endpoint: K, signal: AbortSignal, params = new URLSearchParams()
): Promise<SecurityReads[K]> {
  const url = new URL(APP_CONFIG.apiBaseUrl + '/api/v1/security/' + endpoint, window.location.origin);
  url.search = params.toString();
  const response = await fetch(url, { headers: authHeaders(), signal, cache: 'no-store' });
  return parseJsonOrThrow<SecurityReads[K]>(response);
}

export async function reviewLoginAttempt(
  attemptId: number,
  payload: {
    false_negative_status: FalseNegativeStatus;
    is_malicious?: boolean;
    auditor_notes?: string;
  }
): Promise<LoginAttemptRecord> {
  const res = await fetch(
    `${APP_CONFIG.apiBaseUrl}/api/v1/security/attempts/${attemptId}/review`,
    {
      method: 'PATCH',
      headers: authHeaders(),
      body: JSON.stringify(payload),
    }
  );
  return parseJsonOrThrow<LoginAttemptRecord>(res);
}

export type BroadcastPortal = 'all' | 'command-center' | 'ai-portal' | 'security-auditor';
export type BroadcastSeverity = 'info' | 'warning' | 'critical';

export interface BroadcastMessageRecord {
  id: number;
  title: string;
  body: string;
  severity: BroadcastSeverity | string;
  target_portal: BroadcastPortal | string;
  sender_sub: string;
  sender_role: string;
  created_at: string;
  is_read: boolean;
}

export interface BroadcastFeedResponse {
  unread_count: number;
  messages: BroadcastMessageRecord[];
}

export async function fetchMyMessages(): Promise<BroadcastFeedResponse> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/messages`, {
    headers: authHeaders(),
  });
  return parseJsonOrThrow<BroadcastFeedResponse>(res);
}

export async function markMessageRead(messageId: number): Promise<void> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/messages/${messageId}/read`, {
    method: 'POST',
    headers: authHeaders(),
  });
  await parseJsonOrThrow<{ status: string }>(res);
}

export async function markAllMessagesRead(): Promise<void> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/messages/read-all`, {
    method: 'POST',
    headers: authHeaders(),
  });
  await parseJsonOrThrow<{ status: string }>(res);
}

export async function fetchAdminBroadcastMessages(signal?: AbortSignal): Promise<BroadcastMessageRecord[]> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/security/messages`, {
    headers: authHeaders(),
    signal,
  });
  return parseJsonOrThrow<BroadcastMessageRecord[]>(res);
}

export async function sendBroadcastMessage(payload: {
  title: string;
  body: string;
  severity: BroadcastSeverity;
  target_portal: BroadcastPortal;
}): Promise<BroadcastMessageRecord> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/security/messages`, {
    method: 'POST',
    headers: authHeaders(),
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<BroadcastMessageRecord>(res);
}

export async function deleteBroadcastMessage(
  messageId: number
): Promise<{ status: string; id: number }> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/security/messages/${messageId}`, {
    method: 'DELETE',
    headers: authHeaders(),
  });
  return parseJsonOrThrow<{ status: string; id: number }>(res);
}

export interface TotpSetupResponse {
  secret: string;
  otpauth_uri: string;
  qr_data_url: string;
}

export interface SecurityEmailDispatchResponse {
  total_targets: number;
  sent_count: number;
  failed_count: number;
  recipients: string[];
  app_codes?: string[];
  errors: string[];
}

export interface DirectEmailReplyRecord {
  id: string;
  thread_id: string;
  app_code: string;
  sender_email: string;
  sender_name: string;
  subject: string;
  reply_body: string;
  auto_reply_sent: boolean;
  received_at: string;
}

export async function fetchDirectEmailReplies(
  limit = 100,
  signal?: AbortSignal
): Promise<DirectEmailReplyRecord[]> {
  const res = await fetch(
    `${APP_CONFIG.apiBaseUrl}/api/v1/security/email-replies?limit=${limit}`,
    {
      headers: authHeaders(),
      signal,
    }
  );
  return parseJsonOrThrow<DirectEmailReplyRecord[]>(res);
}

export interface SecurityEmailUsageRecord {
  daily_limit: number;
  used_today: number;
  remaining_today: number;
  breakdown: Record<string, number>;
}

export async function fetchSecurityEmailUsage(signal?: AbortSignal): Promise<SecurityEmailUsageRecord> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/security/email-usage`, {
    headers: authHeaders(),
    signal,
  });
  return parseJsonOrThrow<SecurityEmailUsageRecord>(res);
}

export async function setupTotp(): Promise<TotpSetupResponse> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/auth/totp/setup`, {
    method: 'POST',
    headers: authHeaders(),
  });
  return parseJsonOrThrow<TotpSetupResponse>(res);
}

export async function confirmTotp(code: string): Promise<SecurityUserRecord> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/auth/totp/confirm`, {
    method: 'POST',
    headers: authHeaders(),
    body: JSON.stringify({ code }),
  });
  return parseJsonOrThrow<SecurityUserRecord>(res);
}

export async function disableTotp(): Promise<SecurityUserRecord> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/auth/totp/disable`, {
    method: 'POST',
    headers: authHeaders(),
  });
  return parseJsonOrThrow<SecurityUserRecord>(res);
}

export async function sendSecurityEmail(payload: {
  recipient_mode: 'all' | 'user';
  user_id?: string | null;
  subject: string;
  message: string;
  severity: BroadcastSeverity;
}): Promise<SecurityEmailDispatchResponse> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/security/emails`, {
    method: 'POST',
    headers: authHeaders(),
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<SecurityEmailDispatchResponse>(res);
}

export type ComplaintStatus = 'received' | 'under_progress' | 'details_requested' | 'resolved';
export type ComplaintSeverity = 'low' | 'medium' | 'high' | 'critical';

export interface AdminComplaintUpdateRecord {
  email_status?: 'queued' | 'sent' | 'failed' | 'retrying' | 'sending' | 'unknown' | null;
  id: number;
  actor_sub: string;
  actor_role: string;
  status: ComplaintStatus | string;
  message: string;
  created_at: string;
}

export interface AdminComplaintRecord {
  id: string;
  complaint_id: string;
  reporter_username: string;
  reporter_email: string;
  reporter_role: string;
  source_portal: string;
  category: string;
  severity: ComplaintSeverity | string;
  subject: string;
  description: string;
  reference_id?: string | null;
  status: ComplaintStatus | string;
  auditor_note?: string | null;
  updated_by?: string | null;
  created_at: string;
  updated_at: string;
  resolved_at?: string | null;
  updates: AdminComplaintUpdateRecord[];
}

export interface ComplaintPage {
  rows: Pick<AdminComplaintRecord, 'id' | 'complaint_id' | 'subject' | 'status' | 'severity' | 'updated_at'>[];
  detail: AdminComplaintRecord | null;
  total: number;
  matches: number;
  offset: number;
  counts: Record<string, number>;
  max_active: number | null;
}

export async function fetchComplaintPage(auditor: boolean, params: URLSearchParams, signal: AbortSignal) {
  const scope = auditor ? 'security/' : '';
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/${scope}complaints/page?${params}`, {
    headers: authHeaders(),
    signal,
  });
  return parseJsonOrThrow<ComplaintPage>(res);
}

export async function createAdminComplaint(payload: {
  source_portal: string;
  category: string;
  severity: ComplaintSeverity;
  subject: string;
  description: string;
  reference_id?: string | null;
}): Promise<AdminComplaintRecord> {
  const res = await fetch(`${APP_CONFIG.apiBaseUrl}/api/v1/complaints`, {
    method: 'POST',
    headers: authHeaders(),
    body: JSON.stringify(payload),
  });
  return parseJsonOrThrow<AdminComplaintRecord>(res);
}

export async function replyToAdminComplaint(
  complaintId: string,
  message: string
): Promise<AdminComplaintRecord> {
  const res = await fetch(
    `${APP_CONFIG.apiBaseUrl}/api/v1/complaints/${encodeURIComponent(complaintId)}/reply`,
    {
      method: 'POST',
      headers: authHeaders(),
      body: JSON.stringify({ message }),
    }
  );
  return parseJsonOrThrow<AdminComplaintRecord>(res);
}

export async function updateSecurityComplaintStatus(
  complaintId: string,
  status: ComplaintStatus,
  expected_updated_at: string,
  message?: string | null
): Promise<AdminComplaintRecord> {
  const res = await fetch(
    `${APP_CONFIG.apiBaseUrl}/api/v1/security/complaints/${encodeURIComponent(complaintId)}/status`,
    {
      method: 'PATCH',
      headers: authHeaders(),
      body: JSON.stringify({ status, expected_updated_at, message: message?.trim() || null }),
    }
  );
  return parseJsonOrThrow<AdminComplaintRecord>(res);
}
