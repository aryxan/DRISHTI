import React, { useEffect, useState } from 'react';
import { getAuthToken, sanitizeToken, setStoredAuthToken } from '../config/env';
import { useIntelligence } from '../context/IntelligenceContext';
import { KeyRound, Shield, User, X } from 'lucide-react';

export type UserRole = 'ADMIN' | 'OPERATOR' | 'ANALYST' | 'VIEWER';

interface LoginModalProps {
  isOpen: boolean;
  onClose: () => void;
  username: string;
  role: UserRole;
  onSaveSession: (username: string, role: UserRole) => void;
}

export const LoginModal: React.FC<LoginModalProps> = ({
  isOpen,
  onClose,
  username: initialUsername,
  role: initialRole,
  onSaveSession,
}) => {
  const { reconnectAndRefresh } = useIntelligence();
  const [username, setUsername] = useState(initialUsername || 'operator.b');
  const [role, setRole] = useState<UserRole>(initialRole || 'ANALYST');
  const [bearerToken, setBearerToken] = useState(() => getAuthToken());

  useEffect(() => {
    if (isOpen) {
      setUsername(initialUsername || 'operator.b');
      setRole(initialRole || 'ANALYST');
      setBearerToken(getAuthToken());
    }
  }, [isOpen, initialUsername, initialRole]);

  if (!isOpen) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setStoredAuthToken(sanitizeToken(bearerToken));
    onSaveSession(username.trim() || 'operator.b', role);
    await reconnectAndRefresh();
    onClose();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/60 backdrop-blur-xs drishti-modal-backdrop-open">
      <div className="bg-white border border-[#D9E2EC] rounded-[12px] max-w-md w-full p-6 shadow-2xl relative text-[#172C41] drishti-modal-panel-open">
        <button
          type="button"
          onClick={onClose}
          aria-label="Close modal"
          className="absolute top-4 right-4 p-1.5 rounded-[8px] text-[#465E73] hover:text-[#172C41] hover:bg-[#F3F6FA] cursor-pointer"
        >
          <X className="w-4 h-4" />
        </button>

        <div className="pb-4 mb-5 border-b border-[#D9E2EC]">
          <div className="text-[11px] font-bold tracking-[0.12em] uppercase text-[#175999] mb-1">
            DRISHTI · Secure session
          </div>
          <h2 className="text-[20px] font-semibold text-[#172C41]">
            Operator Session &amp; Token
          </h2>
          <p className="text-[13px] text-[#465E73] mt-0.5">
            Configure operator call-sign, RBAC role &amp; backend Bearer JWT token.
          </p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-[12px] font-medium text-[#172C41] mb-1.5">
              Operator Identifier / Call-sign
            </label>
            <div className="relative">
              <User className="w-4 h-4 text-[#465E73] absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
                className="w-full h-10 bg-[#F8FAFC] border border-[#D9E2EC] focus:border-[#175999] rounded-[8px] pl-9 pr-3 text-[13px] text-[#172C41] focus:outline-none"
              />
            </div>
          </div>

          <div>
            <label className="block text-[12px] font-medium text-[#172C41] mb-1.5">
              Security Access Role (RBAC)
            </label>
            <div className="grid grid-cols-2 gap-2">
              {(['OPERATOR', 'ADMIN', 'ANALYST', 'VIEWER'] as UserRole[]).map((r) => (
                <button
                  type="button"
                  key={r}
                  onClick={() => setRole(r)}
                  className={`h-9 rounded-[8px] border text-[12px] font-medium flex items-center justify-center gap-1.5 transition-colors cursor-pointer ${
                    role === r
                      ? 'bg-[#175999] border-[#175999] text-white'
                      : 'bg-[#F8FAFC] border-[#D9E2EC] text-[#172C41] hover:bg-[#F3F6FA]'
                  }`}
                >
                  <Shield className="w-3.5 h-3.5" />
                  {r}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="block text-[12px] font-medium text-[#172C41] mb-1.5">
              Backend Bearer JWT Token (Optional)
            </label>
            <div className="relative">
              <KeyRound className="w-4 h-4 text-[#465E73] absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="password"
                value={bearerToken}
                onChange={(e) => setBearerToken(e.target.value)}
                placeholder="Paste JWT for protected API endpoints"
                className="w-full h-10 bg-[#F8FAFC] border border-[#D9E2EC] focus:border-[#175999] rounded-[8px] pl-9 pr-3 text-[13px] text-[#172C41] focus:outline-none"
              />
            </div>
          </div>

          <div className="pt-2">
            <button
              type="submit"
              className="w-full h-10 rounded-[8px] bg-[#175999] hover:bg-[#104779] text-white text-[13px] font-semibold transition-colors cursor-pointer"
            >
              Save &amp; Sync Session
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
