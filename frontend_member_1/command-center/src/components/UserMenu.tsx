import React, { useState, useRef, useEffect } from 'react';
import { useAuth } from '../context/AuthContext';
import { LogOut, UserCircle2 } from 'lucide-react';

interface UserMenuProps {
  onOpenLogin?: () => void;
  onOpenProfile?: () => void;
}

/**
 * Exact circular user silhouette icon matching the reference design:
 * Circle outline ring, solid round head, and solid curved shoulders/torso.
 */
export const ProfileAvatarIcon: React.FC<{ className?: string }> = ({
  className = 'w-7 h-7 text-slate-900',
}) => (
  <svg
    viewBox="0 0 24 24"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    className={className}
  >
    {/* Outer circle boundary ring */}
    <circle cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="1.8" />
    {/* Solid silhouette head */}
    <circle cx="12" cy="8.3" r="3.1" fill="currentColor" />
    {/* Solid silhouette shoulders / torso */}
    <path
      d="M5.8 19.3C6.7 15.6 9.1 13.6 12 13.6C14.9 13.6 17.3 15.6 18.2 19.3C16.5 20.9 14.4 21.8 12 21.8C9.6 21.8 7.5 20.9 5.8 19.3Z"
      fill="currentColor"
    />
  </svg>
);

export const UserMenu: React.FC<UserMenuProps> = ({ onOpenLogin, onOpenProfile }) => {
  const { user, isAuthenticated, logout } = useAuth();
  const [isOpen, setIsOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  // Close dropdown when clicking outside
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

  // If unauthenticated: Profile icon triggers login
  if (!isAuthenticated || !user) {
    return (
      <div className="relative" ref={menuRef}>
        <button
          onClick={() => {
            if (onOpenLogin) onOpenLogin();
            else setIsOpen(!isOpen);
          }}
          title="Operator Login"
          className="relative p-0.5 rounded-full text-slate-900 hover:text-black hover:scale-105 transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-slate-400/40"
        >
          <ProfileAvatarIcon className="w-7 h-7 text-slate-900 hover:text-black transition-colors" />
        </button>
      </div>
    );
  }

  return (
    <div className="relative" ref={menuRef}>
      {/* Profile Icon matching user reference image */}
      <button
        onClick={() => setIsOpen(!isOpen)}
        title="Operator Profile"
        className="relative p-0.5 rounded-full text-slate-900 hover:text-black hover:scale-105 transition-all cursor-pointer focus:outline-none focus:ring-2 focus:ring-slate-400/40"
      >
        <ProfileAvatarIcon className="w-7 h-7 text-slate-900 hover:text-black transition-colors" />
      </button>

      {/* Profile Dropdown Popover */}
      {isOpen && (
        <div className="absolute right-0 mt-2 w-64 bg-white border border-slate-200 rounded-xl shadow-2xl p-4 z-50 animate-in fade-in slide-in-from-top-1 text-[#0F172A]">
          {/* Header with Avatar & Name */}
          <div className="flex items-center gap-3 pb-3">
            <div className="w-10 h-10 rounded-full flex items-center justify-center text-slate-900 shrink-0">
              <ProfileAvatarIcon className="w-9 h-9 text-slate-900" />
            </div>
            <div className="flex flex-col min-w-0">
              <span className="text-[10px] text-slate-400 font-mono uppercase tracking-wider font-semibold">
                Operator Profile
              </span>
              <h3 className="text-sm font-bold text-[#0F172A] truncate">
                {user.display_name || user.username}
              </h3>
              <p className="text-[11px] font-mono text-slate-500 truncate">
                @{user.username}
              </p>
              <span
                className={`mt-1 inline-flex w-fit px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold uppercase ${
                  user.availability_status === 'holiday'
                    ? 'bg-blue-100 text-blue-800'
                    : user.availability_status === 'away'
                    ? 'bg-amber-100 text-amber-800'
                    : 'bg-emerald-100 text-emerald-800'
                }`}
              >
                {user.availability_status === 'holiday'
                  ? 'Holiday'
                  : user.availability_status === 'away'
                  ? 'Away'
                  : 'At Work'}
              </span>
            </div>
          </div>

          {/* Profile & Exit / Sign Out Buttons */}
          <div className="pt-2.5 border-t border-slate-200 space-y-2">
            {onOpenProfile && (
              <button
                type="button"
                onClick={() => {
                  setIsOpen(false);
                  onOpenProfile();
                }}
                className="w-full flex items-center justify-center gap-2 px-3 py-2 text-xs font-semibold text-[#0F172A] bg-slate-100 hover:bg-slate-200 rounded-lg transition-colors cursor-pointer"
              >
                <UserCircle2 className="w-3.5 h-3.5 text-[#1D4ED8]" />
                <span>My Profile</span>
              </button>
            )}
            <button
              onClick={() => {
                logout();
                setIsOpen(false);
              }}
              className="w-full flex items-center justify-center gap-2 px-3 py-2 text-xs font-semibold text-white bg-[#C2410C] hover:bg-[#9A3412] rounded-lg transition-colors cursor-pointer shadow-2xs"
            >
              <LogOut className="w-3.5 h-3.5" />
              <span>Sign Out Operator</span>
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
