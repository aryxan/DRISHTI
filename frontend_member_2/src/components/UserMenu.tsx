import React, { useState, useRef, useEffect } from 'react';
import { LogOut, KeyRound } from 'lucide-react';
import type { UserRole } from './LoginModal';

interface UserMenuProps {
  username: string;
  role: UserRole;
  isAuthenticated: boolean;
  onOpenLogin: () => void;
  onLogout: () => void;
}

export const ProfileAvatarIcon: React.FC<{ className?: string }> = ({
  className = 'w-7 h-7 text-[#10365B]',
}) => (
  <svg
    viewBox="0 0 24 24"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    className={className}
  >
    <circle cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="1.8" />
    <circle cx="12" cy="8.3" r="3.1" fill="currentColor" />
    <path
      d="M5.8 19.3C6.7 15.6 9.1 13.6 12 13.6C14.9 13.6 17.3 15.6 18.2 19.3C16.5 20.9 14.4 21.8 12 21.8C9.6 21.8 7.5 20.9 5.8 19.3Z"
      fill="currentColor"
    />
  </svg>
);

export const UserMenu: React.FC<UserMenuProps> = ({
  username,
  role,
  isAuthenticated,
  onOpenLogin,
  onLogout,
}) => {
  const [isOpen, setIsOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    };
    if (isOpen) {
      document.addEventListener('mousedown', handleClickOutside);
    }
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
    };
  }, [isOpen]);

  if (!isAuthenticated) {
    return (
      <div className="relative" ref={menuRef}>
        <button
          onClick={onOpenLogin}
          title="Operator Login"
          className="relative p-0.5 rounded-full text-[#10365B] hover:scale-105 transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-[#175999]/30"
        >
          <ProfileAvatarIcon className="w-7 h-7" />
        </button>
      </div>
    );
  }

  return (
    <div className="relative" ref={menuRef}>
      <button
        onClick={() => setIsOpen(!isOpen)}
        title="Operator Profile"
        className="relative p-0.5 rounded-full text-[#10365B] hover:scale-105 transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-[#175999]/30"
      >
        <ProfileAvatarIcon className="w-7 h-7" />
      </button>

      {isOpen && (
        <div className="absolute right-0 mt-2 w-64 bg-white border border-[#E4E7EC] rounded-[10px] shadow-xl p-4 z-50 text-[#101828]">
          <div className="flex items-center gap-3 pb-3">
            <div className="w-10 h-10 rounded-full flex items-center justify-center shrink-0">
              <ProfileAvatarIcon className="w-9 h-9" />
            </div>
            <div className="flex flex-col min-w-0">
              <span className="text-[11px] text-[#667085] font-medium">
                Account profile
              </span>
              <h3 className="text-[14px] font-semibold text-[#101828] truncate">
                {username === 'operator.b' ? 'Operator B' : username}
              </h3>
              <p className="text-[12px] text-[#667085] truncate">
                @{username} · {role}
              </p>
            </div>
          </div>

          <div className="pt-3 border-t border-[#E4E7EC] space-y-2">
            <button
              type="button"
              onClick={() => {
                setIsOpen(false);
                onOpenLogin();
              }}
              className="w-full h-9 flex items-center justify-center gap-2 px-3 text-[13px] font-medium text-[#101828] bg-[#F7F9FC] hover:bg-[#EFF6FF] border border-[#E4E7EC] rounded-[8px] transition-colors cursor-pointer"
            >
              <KeyRound className="w-4 h-4 text-[#175CD3]" />
              <span>Session &amp; Token</span>
            </button>
            <button
              type="button"
              onClick={() => {
                onLogout();
                setIsOpen(false);
              }}
              className="w-full h-9 flex items-center justify-center gap-2 px-3 text-[13px] font-medium text-[#B42318] bg-white hover:bg-[#FEF3F2] border border-[#FECDCA] rounded-[8px] transition-colors cursor-pointer"
            >
              <LogOut className="w-4 h-4" />
              <span>Sign out</span>
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
