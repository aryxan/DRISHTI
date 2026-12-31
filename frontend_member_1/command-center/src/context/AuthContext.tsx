import React, { createContext, useContext, useEffect, useState } from 'react';
import { getAuthToken, JWT_STORAGE_KEY, setStoredAuthToken } from '../config/env';
import {
  checkSession, endSession, mapBackendRoleToFrontend, restoreSession, saveTrustedDeviceToken,
  type AuthLoginChallengeResponse, type AuthVerifyOtpResponse, type SecurityUserRecord,
} from '../services/securityApi';
import { wsService } from '../services/websocket';
import type { UserSession } from '../types/auth';

type LoginResult = AuthLoginChallengeResponse | AuthVerifyOtpResponse;

interface AuthContextType {
  user: UserSession | null;
  restoring: boolean;
  isAuthenticated: boolean;
  hasBearerToken: boolean;
  login: (result: LoginResult) => void;
  updateUserProfile: (patch: Partial<UserSession>) => void;
  logout: () => void;
}

const SESSION = 'drishti_browser_session';
const EXPIRY = 'drishti_access_expiry';
export const SELECTED_PORTAL_KEY = 'drishti_selected_portal';
const AuthContext = createContext<AuthContextType | undefined>(undefined);

function profile(record: SecurityUserRecord, token: string, expiry: string): UserSession {
  return {
    user_id: record.id,
    username: record.username,
    display_name: record.full_name,
    email: record.email,
    phone_number: record.phone_number,
    availability_status: record.availability_status === 'away' || record.availability_status === 'holiday'
      ? record.availability_status : 'at_work',
    department: record.department,
    location: record.location,
    bio: record.bio,
    last_signed_in_at: record.last_signed_in_at,
    role: mapBackendRoleToFrontend(record.role),
    allowed_dashboards: record.allowed_dashboards,
    totp_enabled: record.totp_enabled,
    token,
    session_expires_at: expiry,
  };
}

function storeAccess(result: LoginResult) {
  if (!result.user || !result.access_token || !result.expires_at) {
    throw new Error('Incomplete sign-in response. Please try again.');
  }
  sessionStorage.setItem(EXPIRY, result.expires_at);
  setStoredAuthToken(result.access_token);
  return profile(result.user, result.access_token, result.expires_at);
}

function clearTab() {
  setStoredAuthToken('');
  sessionStorage.removeItem(EXPIRY);
  sessionStorage.removeItem(SESSION);
  sessionStorage.removeItem(SELECTED_PORTAL_KEY);
}

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<UserSession | null>(null);
  const [restoring, setRestoring] = useState(true);

  const login = (result: LoginResult) => {
    const next = storeAccess(result);
    sessionStorage.removeItem(SELECTED_PORTAL_KEY);
    if (result.trusted_device_token && result.session_id) {
      saveTrustedDeviceToken([next.username, next.email], result.trusted_device_token);
      localStorage.setItem(SESSION, result.session_id);
      sessionStorage.setItem(SESSION, result.session_id);
    } else {
      localStorage.removeItem(SESSION);
      sessionStorage.removeItem(SESSION);
      localStorage.removeItem('drishti_trusted_devices');
    }
    setUser(next);
  };

  useEffect(() => {
    let cancelled = false;
    let pending = false;
    const check = async () => {
      if (pending) return;
      pending = true;
      try {
        const token = sessionStorage.getItem(JWT_STORAGE_KEY);
        const expiry = sessionStorage.getItem(EXPIRY) || '';
        const id = sessionStorage.getItem(SESSION) || (!token && localStorage.getItem(SESSION));
        if (token && Date.parse(expiry) > Date.now()) {
          const record = await checkSession();
          if (cancelled) return;
          if (record) {
            setUser(profile(record, token, expiry));
            return;
          }
        }
        if (id && id === localStorage.getItem(SESSION)) {
          const restored = await restoreSession(id);
          if (cancelled || id !== localStorage.getItem(SESSION)) return;
          if (restored) {
            sessionStorage.setItem(SESSION, id);
            setUser(storeAccess(restored));
            return;
          }
          localStorage.removeItem(SESSION);
        }
        if (!cancelled) {
          clearTab();
          setUser(null);
        }
      } catch {
        // A transient network failure must never authorize a cached profile.
        if (!cancelled && (!user || Date.parse(user.session_expires_at) <= Date.now())) {
          setUser(null);
        }
      } finally {
        pending = false;
        if (!cancelled) setRestoring(false);
      }
    };

    if (!user && restoring) void check();
    if (!user) return () => { cancelled = true; };
    if (user.token) {
      wsService.connect();
    }
    const onRevoked = () => {
      cancelled = true;
      wsService.disconnect();
      localStorage.removeItem(SESSION);
      localStorage.removeItem('drishti_trusted_devices');
      clearTab();
      setUser(null);
      window.location.replace('/');
    };
    const onStorage = (event: StorageEvent) => {
      const id = sessionStorage.getItem(SESSION);
      if (id && event.key === SESSION && event.newValue !== id) {
        cancelled = true;
        clearTab();
        setUser(null);
      }
    };
    const onFocus = () => { void check(); };
    const timer = window.setInterval(onFocus, 60000);
    const expiryTimer = window.setTimeout(onFocus,
      Math.max(0, Date.parse(user.session_expires_at) - Date.now()));
    window.addEventListener('drishti:session-revoked', onRevoked);
    window.addEventListener('storage', onStorage);
    window.addEventListener('focus', onFocus);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
      window.clearTimeout(expiryTimer);
      window.removeEventListener('drishti:session-revoked', onRevoked);
      window.removeEventListener('storage', onStorage);
      window.removeEventListener('focus', onFocus);
    };
  }, [user, restoring]);

  const logout = () => {
    void endSession().catch(() => undefined);
    localStorage.removeItem(SESSION);
    localStorage.removeItem('drishti_trusted_devices');
    clearTab();
    setUser(null);
    window.location.replace('/');
  };

  return (
    <AuthContext.Provider value={{
      user, restoring, isAuthenticated: !!user, hasBearerToken: Boolean(getAuthToken()),
      login, logout,
      updateUserProfile: patch => setUser(prev => (prev ? { ...prev, ...patch } : null)),
    }}>
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = (): AuthContextType => {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used within an AuthProvider');
  return ctx;
};
