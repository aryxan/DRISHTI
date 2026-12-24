import React, { createContext, useContext, useState, useEffect } from 'react';
import { APP_CONFIG } from '../config/env';
import type { UserRole, UserSession } from '../types/auth';

interface AuthContextType {
  user: UserSession | null;
  isAuthenticated: boolean;
  hasBearerToken: boolean;
  login: (role: UserRole, username?: string, bearerToken?: string) => void;
  setBearerToken: (token: string) => void;
  logout: () => void;
  switchRole: (role: UserRole) => void;
}

function getInitialUser(): UserSession | null {
  if (typeof window === 'undefined') return null;
  const saved = window.localStorage.getItem('drishti_user_session');
  if (saved) {
    try {
      const parsed = JSON.parse(saved) as UserSession;
      if (parsed.token?.startsWith('mock-jwt-token') && !APP_CONFIG.demoMode) {
        window.localStorage.removeItem('drishti_user_session');
        window.localStorage.removeItem('drishti_jwt_token');
      } else {
        return parsed;
      }
    } catch {
      window.localStorage.removeItem('drishti_user_session');
    }
  }

  return {
    user_id: 'usr-ops-local',
    username: 'operator',
    display_name: 'Command Operator',
    role: 'OPERATOR',
    token: APP_CONFIG.apiToken || '',
    session_expires_at: new Date(Date.now() + 8 * 3600 * 1000).toISOString(),
  };
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<UserSession | null>(getInitialUser);

  useEffect(() => {
    if (user) {
      window.localStorage.setItem('drishti_user_session', JSON.stringify(user));
      if (user.token && !user.token.startsWith('mock-jwt-token')) {
        window.localStorage.setItem('drishti_jwt_token', user.token);
      } else if (!APP_CONFIG.apiToken) {
        window.localStorage.removeItem('drishti_jwt_token');
      }
    } else {
      window.localStorage.removeItem('drishti_user_session');
      window.localStorage.removeItem('drishti_jwt_token');
    }
  }, [user]);

  const login = (role: UserRole, username = 'operator', bearerToken?: string) => {
    const cleanToken = bearerToken?.trim() ?? user?.token ?? APP_CONFIG.apiToken ?? '';
    const session: UserSession = {
      user_id: `usr-${role.toLowerCase()}-${Date.now().toString().slice(-4)}`,
      username,
      display_name: username.replace(/[._]/g, ' ').toUpperCase(),
      role,
      token: cleanToken,
      session_expires_at: new Date(Date.now() + 8 * 3600 * 1000).toISOString(),
    };
    setUser(session);
  };

  const setBearerToken = (token: string) => {
    const trimmed = token.trim();
    if (trimmed) {
      window.localStorage.setItem('drishti_jwt_token', trimmed);
    } else {
      window.localStorage.removeItem('drishti_jwt_token');
    }
    setUser((prev) =>
      prev
        ? { ...prev, token: trimmed }
        : {
            user_id: 'usr-ops-local',
            username: 'operator',
            display_name: 'Command Operator',
            role: 'OPERATOR',
            token: trimmed,
            session_expires_at: new Date(Date.now() + 8 * 3600 * 1000).toISOString(),
          }
    );
  };

  const logout = () => {
    setUser(null);
  };

  const switchRole = (role: UserRole) => {
    if (!user) return;
    setUser({ ...user, role });
  };

  const hasBearerToken = Boolean(user?.token || APP_CONFIG.apiToken);

  return (
    <AuthContext.Provider
      value={{
        user,
        isAuthenticated: !!user,
        hasBearerToken,
        login,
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
