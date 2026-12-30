import React, { createContext, useContext, useState, useEffect } from 'react';
import { APP_CONFIG, getAuthToken, setStoredAuthToken } from '../config/env';
import type { UserRole, UserSession } from '../types/auth';

interface AuthContextType {
  user: UserSession | null;
  isAuthenticated: boolean;
  hasBearerToken: boolean;
  login: (
    role: UserRole,
    username: string,
    bearerToken?: string,
    profile?: Partial<UserSession>
  ) => void;
  updateUserProfile: (patch: Partial<UserSession>) => void;
  setBearerToken: (token: string) => void;
  logout: () => void;
  switchRole: (role: UserRole) => void;
}

function getInitialUser(): UserSession | null {
  const activeToken = getAuthToken();

  if (typeof window === 'undefined') return null;
  const saved = window.localStorage.getItem('drishti_user_session');
  if (saved) {
    try {
      const parsed = JSON.parse(saved) as UserSession;
      if (parsed.token?.startsWith('mock-jwt-token') && !APP_CONFIG.demoMode) {
        window.localStorage.removeItem('drishti_user_session');
      } else {
        return {
          ...parsed,
          token: activeToken || parsed.token || '',
        };
      }
    } catch {
      window.localStorage.removeItem('drishti_user_session');
    }
  }

  return null;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<UserSession | null>(getInitialUser);

  useEffect(() => {
    if (user) {
      window.localStorage.setItem('drishti_user_session', JSON.stringify(user));
      if (user.token) {
        setStoredAuthToken(user.token);
      }
    } else {
      window.localStorage.removeItem('drishti_user_session');
      setStoredAuthToken('');
    }
  }, [user]);

  const login = (
    role: UserRole,
    username: string,
    bearerToken?: string,
    profile?: Partial<UserSession>
  ) => {
    const cleanToken =
      bearerToken !== undefined ? setStoredAuthToken(bearerToken) : getAuthToken();
    const session: UserSession = {
      user_id: profile?.user_id || `usr-${role.toLowerCase()}-${Date.now().toString().slice(-4)}`,
      username,
      display_name: profile?.display_name || username.replace(/[._]/g, ' ').toUpperCase(),
      email: profile?.email,
      phone_number: profile?.phone_number,
      availability_status: profile?.availability_status || 'at_work',
      department: profile?.department,
      location: profile?.location,
      bio: profile?.bio,
      last_signed_in_at: profile?.last_signed_in_at,
      role,
      allowed_dashboards: profile?.allowed_dashboards,
      token: cleanToken,
      session_expires_at:
        profile?.session_expires_at || new Date(Date.now() + 8 * 3600 * 1000).toISOString(),
    };
    setUser(session);
  };

  const updateUserProfile = (patch: Partial<UserSession>) => {
    setUser((prev) => (prev ? { ...prev, ...patch } : null));
  };

  const setBearerToken = (token: string) => {
    const cleanToken = setStoredAuthToken(token);
    setUser((prev) => (prev ? { ...prev, token: cleanToken } : null));
  };

  const logout = () => {
    setUser(null);
    if (typeof window !== 'undefined') {
      window.sessionStorage.removeItem('drishti_landing_verified');
      window.location.assign('/');
    }
  };

  const switchRole = (role: UserRole) => {
    if (!user) return;
    setUser({ ...user, role });
  };

  const hasBearerToken = Boolean(user?.token || getAuthToken());

  return (
    <AuthContext.Provider
      value={{
        user,
        isAuthenticated: !!user,
        hasBearerToken,
        login,
        updateUserProfile,
        setBearerToken,
        logout,
        switchRole,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = (): AuthContextType => {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return ctx;
};
