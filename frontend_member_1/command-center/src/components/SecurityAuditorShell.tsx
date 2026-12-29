import React, { useEffect, useState } from 'react';
import { LoginModal } from './LoginModal';
import { NotificationBell } from './NotificationBell';
import { ProfilePage } from './ProfilePage';
import { UserMenu } from './UserMenu';
import { SecurityAuditorView, type AuditorSubTab } from './SecurityAuditorView';
import { Activity, FileText, MessageSquare, UserCheck, UserPlus, Users } from 'lucide-react';

const HeaderClock: React.FC = () => {
  const [now, setNow] = useState(() => new Date());

  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(id);
  }, []);

  const timeStr = now.toLocaleTimeString('en-GB', {
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
  const dateStr = now.toLocaleDateString('en-US', {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  });

  return (
    <div
      className="hidden sm:flex items-center gap-2 px-2.5 py-1.5 rounded-[6px] bg-[#F7F9FC] border border-[#E4E7EC] text-[12px] text-[#475467] sa-tabular"
      aria-label="Current local date and time"
    >
      <span className="font-medium text-[#101828]">{timeStr}</span>
      <span className="hidden md:inline text-[#CBD5E1]" aria-hidden="true">
        |
      </span>
      <span className="hidden md:inline text-[#667085]">{dateStr}</span>
    </div>
  );
};

export const SecurityAuditorShell: React.FC = () => {
  const [activeTab, setActiveTab] = useState<AuditorSubTab>('users');
  const [pendingCount, setPendingCount] = useState<number>(0);
  const [isLoginModalOpen, setIsLoginModalOpen] = useState(false);
  const [isProfileOpen, setIsProfileOpen] = useState(false);

  const navItems: { id: AuditorSubTab; label: string; icon: typeof Users; badge?: number }[] = [
    { id: 'users', label: 'User Management', icon: Users },
    {
      id: 'pending',
      label: 'Access Requests',
      icon: UserPlus,
      badge: pendingCount > 0 ? pendingCount : undefined,
    },
    { id: 'attempts', label: 'Login Activity', icon: Activity },
    { id: 'audit', label: 'Audit Logs', icon: FileText },
    { id: 'messages', label: 'Messages', icon: MessageSquare },
  ];

  return (
    <div className="sa-shell min-h-screen flex flex-col bg-[#F7F9FC] text-[#101828] selection:bg-[#175CD3]/15 selection:text-[#175CD3]">
      {/* Unified Enterprise Application Header */}
      <header className="sticky top-0 z-30 bg-white border-b border-[#E4E7EC]">
        <div className="max-w-[1600px] mx-auto px-4 sm:px-6 lg:px-10 h-16 flex items-center justify-between gap-4">
          {/* Left: Brand */}
          <div className="flex items-center gap-3 min-w-0 shrink-0">
            <img
              src="/logo.svg"
              alt="DRISHTI"
              className="w-8 h-8 rounded-[8px] border border-[#E4E7EC] shrink-0"
            />
            <div className="min-w-0">
              <div className="text-[15px] font-semibold tracking-tight text-[#101828] leading-tight">
                DRISHTI
              </div>
              <div className="text-[12px] text-[#667085] leading-tight truncate">
                Security Auditor
              </div>
            </div>
          </div>

          {/* Centre: Primary Navigation (Desktop) */}
          <nav
            aria-label="Security Auditor navigation"
            className="hidden lg:flex items-center h-full gap-1"
          >
            {navItems.map((item) => {
              const Icon = item.icon;
              const isActive = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setActiveTab(item.id)}
                  aria-current={isActive ? 'page' : undefined}
                  className={`relative h-full inline-flex items-center gap-2 px-3.5 text-[13px] font-medium whitespace-nowrap transition-colors duration-150 cursor-pointer focus:outline-none focus-visible:ring-2 focus-visible:ring-[#175CD3]/40 ${
                    isActive
                      ? 'text-[#175CD3]'
                      : 'text-[#475467] hover:text-[#101828] hover:bg-[#F7F9FC]'
                  }`}
                >
                  <Icon className="w-4 h-4 shrink-0" />
                  <span>{item.label}</span>
                  {item.badge !== undefined && (
                    <span className="ml-0.5 px-1.5 py-0.5 rounded-full bg-[#EFF6FF] text-[#175CD3] text-[11px] font-semibold sa-tabular">
                      {item.badge}
                    </span>
                  )}
                  {isActive && (
                    <span
                      aria-hidden="true"
                      className="absolute bottom-0 inset-x-2 h-0.5 bg-[#175CD3] rounded-t-full"
                    />
                  )}
                </button>
              );
            })}
          </nav>

          {/* Right: Clock, Notifications, Profile */}
          <div className="flex items-center gap-2.5 shrink-0">
            <HeaderClock />
            <NotificationBell />
            <UserMenu
              onOpenLogin={() => setIsLoginModalOpen(true)}
              onOpenProfile={() => setIsProfileOpen(true)}
            />
          </div>
        </div>

        {/* Tablet / Mobile Navigation Strip */}
        <nav
          aria-label="Security Auditor mobile navigation"
          className="lg:hidden border-t border-[#E4E7EC] bg-[#F7F9FC]/60 px-4 sm:px-6 overflow-x-auto no-scrollbar"
        >
          <div className="flex items-center gap-1">
            {navItems.map((item) => {
              const Icon = item.icon;
              const isActive = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setActiveTab(item.id)}
                  aria-current={isActive ? 'page' : undefined}
                  className={`relative inline-flex items-center gap-1.5 px-3 py-2.5 text-[13px] font-medium whitespace-nowrap transition-colors duration-150 cursor-pointer ${
                    isActive ? 'text-[#175CD3]' : 'text-[#475467] hover:text-[#101828]'
                  }`}
                >
                  <Icon className="w-3.5 h-3.5 shrink-0" />
                  <span>{item.label}</span>
                  {item.badge !== undefined && (
                    <span className="px-1.5 py-0.5 rounded-full bg-[#EFF6FF] text-[#175CD3] text-[11px] font-semibold sa-tabular">
                      {item.badge}
                    </span>
                  )}
                  {isActive && (
                    <span
                      aria-hidden="true"
                      className="absolute bottom-0 inset-x-1.5 h-0.5 bg-[#175CD3]"
                    />
                  )}
                </button>
              );
            })}
          </div>
        </nav>
      </header>

      {/* Main Content Container */}
      <main className="flex-1 w-full max-w-[1600px] mx-auto px-4 sm:px-6 lg:px-10 py-6 lg:py-8">
        <SecurityAuditorView
          activeTab={activeTab}
          onTabChange={setActiveTab}
          onPendingCountChange={setPendingCount}
          onOpenAuth={() => setIsLoginModalOpen(true)}
        />
      </main>

      {/* Compact Enterprise Footer */}
      <footer className="bg-white border-t border-[#E4E7EC] mt-auto">
        <div className="max-w-[1600px] mx-auto px-4 sm:px-6 lg:px-10 py-4 flex flex-col sm:flex-row items-center justify-between gap-2 text-[12px] text-[#667085]">
          <div className="flex items-center gap-2">
            <UserCheck className="w-3.5 h-3.5 text-[#175CD3]" />
            <span className="font-medium text-[#475467]">DRISHTI · Security Operations</span>
          </div>
          <div className="flex flex-wrap items-center justify-center gap-x-4 gap-y-1">
            <span>Team Netravyuh · Thapar Institute of Engineering &amp; Technology</span>
            <button
              type="button"
              onClick={() => setIsProfileOpen(true)}
              className="text-[#475467] hover:text-[#175CD3] transition-colors cursor-pointer"
            >
              My profile
            </button>
          </div>
        </div>
      </footer>

      <LoginModal
        isOpen={isLoginModalOpen}
        onClose={() => setIsLoginModalOpen(false)}
      />
      <ProfilePage
        isOpen={isProfileOpen}
        onClose={() => setIsProfileOpen(false)}
      />
    </div>
  );
};
