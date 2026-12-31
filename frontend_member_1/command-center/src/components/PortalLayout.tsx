import { ThemeToggle } from './ThemeToggle';
import React, { useEffect, useState } from 'react';
import { Menu, ShieldAlert, X } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { AdminComplaintModal } from './AdminComplaintModal';
import { NotificationBell } from './NotificationBell';
import { UserMenu } from './UserMenu';

export interface PortalNavItem {
  id: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
  badge?: number;
}

export interface PortalFooterLink {
  label: string;
  onClick?: () => void;
  href?: string;
}

interface PortalHeaderProps {
  moduleName: string;
  navItems: PortalNavItem[];
  activeNavId: string;
  onSelectNav: (id: string) => void;
  searchSlot?: React.ReactNode;
  connectionSlot?: React.ReactNode;
  onOpenLogin: () => void;
  onOpenProfile: () => void;
}

type FontScale = 'sm' | 'md' | 'lg';
const FONT_SCALE_KEY = 'drishti_font_scale';
const FONT_SCALE_PX: Record<FontScale, string> = {
  sm: '14px',
  md: '16px',
  lg: '18px',
};

const PortalClock: React.FC = () => {
  const [now, setNow] = useState(() => new Date());

  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(id);
  }, []);

  const timeStr = now.toLocaleTimeString('en-IN', {
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    timeZone: 'Asia/Kolkata',
  });
  const dateStr = now.toLocaleDateString('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    timeZone: 'Asia/Kolkata',
  });

  return (
    <div
      className="hidden sm:flex flex-col items-end leading-tight sa-tabular"
      aria-label="Current India Standard Time and date"
    >
      <span className="text-[13px] font-semibold text-[#172C41]">{timeStr} IST</span>
      <span className="text-[11px] text-[#465E73]">{dateStr}</span>
    </div>
  );
};

export const PortalHeader: React.FC<PortalHeaderProps> = ({
  moduleName,
  navItems,
  activeNavId,
  onSelectNav,
  searchSlot,
  connectionSlot,
  onOpenLogin,
  onOpenProfile,
}) => {
  const [fontScale, setFontScale] = useState<FontScale>(() => {
    if (typeof window === 'undefined') return 'md';
    const saved = window.localStorage.getItem(FONT_SCALE_KEY) as FontScale | null;
    return saved === 'sm' || saved === 'lg' ? saved : 'md';
  });
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [complaintOpen, setComplaintOpen] = useState(false);
  const { isAuthenticated } = useAuth();
  const sourcePortal = moduleName.toLowerCase().includes('security')
    ? 'security-auditor'
    : moduleName.toLowerCase().includes('investigation') || moduleName.toLowerCase().includes('ai')
      ? 'ai-portal'
      : 'command-center';

  useEffect(() => {
    if (typeof document === 'undefined') return;
    document.documentElement.style.fontSize = FONT_SCALE_PX[fontScale];
    window.localStorage.setItem(FONT_SCALE_KEY, fontScale);
    return () => {
      document.documentElement.style.fontSize = '';
    };
  }, [fontScale]);

  return (
    <>
      {/* Level 1 — Utility Bar & Level 2 — Brand Header (scrolls naturally on short viewports) */}
      <div className="w-full">
        {/* Level 1 — Utility Bar */}
        <div className="bg-[#E8EEF5] text-[#10365B] border-b border-[#D9E2EC]">
          <div className="max-w-[1600px] mx-auto px-4 sm:px-6 lg:px-8 min-h-[34px] py-1 flex flex-wrap items-center justify-between gap-2 text-[12px]">
            <div className="flex items-center gap-2.5 min-w-0">
              <span className="font-semibold text-[#10365B] whitespace-nowrap">
                Team Netravyuh
              </span>
              <span className="w-px h-3.5 bg-[#B7C7D8] hidden sm:inline-block" aria-hidden="true" />
              <span className="hidden sm:inline text-[#334E68] truncate">
                Thapar Institute of Engineering &amp; Technology, Patiala
              </span>
            </div>

            <div className="flex items-center gap-2 sm:gap-3 shrink-0">
              <ThemeToggle />
              <a
                href="#main-content"
                className="max-sm:sr-only focus:not-sr-only text-[#10365B] hover:underline font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-[#175999] rounded px-1"
              >
                Skip to main content
              </a>
              <span className="w-px h-3.5 bg-[#B7C7D8]" aria-hidden="true" />
              <div
                className="inline-flex items-center gap-1"
                role="group"
                aria-label="Text size controls"
              >
                <button
                  type="button"
                  onClick={() => setFontScale('sm')}
                  aria-label="Decrease text size"
                  aria-pressed={fontScale === 'sm'}
                  className={`px-1.5 py-0.5 rounded text-[11px] font-semibold cursor-pointer transition-colors ${
                    fontScale === 'sm'
                      ? 'bg-[#10365B] text-white'
                      : 'text-[#10365B] hover:bg-[#D9E2EC]'
                  }`}
                >
                  A−
                </button>
                <button
                  type="button"
                  onClick={() => setFontScale('md')}
                  aria-label="Reset text size"
                  aria-pressed={fontScale === 'md'}
                  className={`px-1.5 py-0.5 rounded text-[11px] font-semibold cursor-pointer transition-colors ${
                    fontScale === 'md'
                      ? 'bg-[#10365B] text-white'
                      : 'text-[#10365B] hover:bg-[#D9E2EC]'
                  }`}
                >
                  A
                </button>
                <button
                  type="button"
                  onClick={() => setFontScale('lg')}
                  aria-label="Increase text size"
                  aria-pressed={fontScale === 'lg'}
                  className={`px-1.5 py-0.5 rounded text-[11px] font-semibold cursor-pointer transition-colors ${
                    fontScale === 'lg'
                      ? 'bg-[#10365B] text-white'
                      : 'text-[#10365B] hover:bg-[#D9E2EC]'
                  }`}
                >
                  A+
                </button>
              </div>
            </div>
          </div>
        </div>

        {/* Level 2 — Primary Brand Header */}
        <header className="bg-white border-b border-[#D9E2EC]">
          <div className="max-w-[1600px] mx-auto px-4 sm:px-6 lg:px-8 min-h-[76px] py-3 flex flex-wrap items-center justify-between gap-4">
            {/* Left: Logo + Brand Name + Module */}
            <div className="flex items-center gap-3.5 min-w-0 shrink-0">
              <img
                src="/logo.svg"
                alt="DRISHTI"
                width={48}
                height={48}
                className="w-11 h-11 sm:w-12 sm:h-12 rounded-[8px] border border-[#D9E2EC] shrink-0"
              />
              <div className="min-w-0">
                <div className="text-[22px] sm:text-[26px] font-bold tracking-tight text-[#10365B] leading-none">
                  DRISHTI
                </div>
                <div className="text-[14px] sm:text-[15px] font-medium text-[#465E73] mt-1 leading-tight">
                  {moduleName}
                </div>
              </div>
            </div>

            {/* Right: Search, Connection Status, Clock, Notifications, Profile */}
            <div className="flex items-center gap-2.5 sm:gap-3.5 flex-wrap">
              {searchSlot}
              {connectionSlot && (
                <>
                  {connectionSlot}
                  <span className="hidden sm:inline-block w-px h-6 bg-[#D9E2EC]" aria-hidden="true" />
                </>
              )}
              <PortalClock />
              <span className="hidden sm:inline-block w-px h-6 bg-[#D9E2EC]" aria-hidden="true" />
              {isAuthenticated && (
                <button
                  type="button"
                  onClick={() => setComplaintOpen(true)}
                  title="Lodge a complaint or check status with Security Auditor"
                  className="inline-flex items-center gap-1.5 h-8 px-2.5 rounded-[8px] border border-[#BFDBFE] bg-[#EFF6FF] hover:bg-[#DBEAFE] text-[#10365B] text-[12px] font-semibold transition-colors cursor-pointer"
                >
                  <ShieldAlert className="w-3.5 h-3.5 text-[#175999]" />
                  <span className="hidden sm:inline">Complaint to Admin</span>
                </button>
              )}
              <NotificationBell />
              <UserMenu onOpenLogin={onOpenLogin} onOpenProfile={onOpenProfile} />
            </div>
          </div>
        </header>
      </div>

      {/* Level 3 — Sticky Solid Navy Primary Navigation Bar */}
      <nav
        aria-label="Primary navigation"
        className="sticky top-0 z-30 bg-[#10365B] text-white border-b border-[#0A2036] shadow-xs"
      >
        <div className="max-w-[1600px] mx-auto px-4 sm:px-6 lg:px-8">
          {/* Mobile toggle row */}
          <div className="flex lg:hidden items-center justify-between h-12">
            <span className="text-[14px] font-medium text-white">
              {navItems.find((n) => n.id === activeNavId)?.label || moduleName}
            </span>
            <button
              type="button"
              onClick={() => setMobileNavOpen((v) => !v)}
              aria-expanded={mobileNavOpen}
              aria-label={mobileNavOpen ? 'Close navigation menu' : 'Open navigation menu'}
              className="p-2 rounded-[6px] text-white hover:bg-[#164C7E] cursor-pointer"
            >
              {mobileNavOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
            </button>
          </div>

          {/* Desktop horizontal nav */}
          <div className="hidden lg:flex items-center overflow-x-auto no-scrollbar">
            {navItems.map((item) => {
              const Icon = item.icon;
              const isActive = activeNavId === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => onSelectNav(item.id)}
                  aria-current={isActive ? 'page' : undefined}
                  className={`relative h-[50px] px-4 inline-flex items-center gap-2 text-[15px] font-medium whitespace-nowrap transition-colors duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#FFAB52] cursor-pointer ${
                    isActive
                      ? 'bg-[#175999] text-white border-b-[3px] border-[#FFAB52]'
                      : 'text-[#E8EEF5] hover:bg-[#164C7E] hover:text-white border-b-[3px] border-transparent'
                  }`}
                >
                  <Icon className="w-4 h-4 shrink-0 text-white" />
                  <span>{item.label}</span>
                  {item.badge !== undefined && item.badge > 0 && (
                    <span className="ml-0.5 px-1.5 py-0.5 rounded-full bg-white text-[#10365B] text-[11px] font-semibold sa-tabular leading-none">
                      {item.badge}
                    </span>
                  )}
                </button>
              );
            })}
            {isAuthenticated && sourcePortal !== 'security-auditor' && (
              <button
                type="button"
                onClick={() => setComplaintOpen(true)}
                className="ml-auto relative h-[50px] px-4 inline-flex items-center gap-2 text-[14px] font-medium whitespace-nowrap text-[#FFE4C4] hover:bg-[#164C7E] hover:text-white border-b-[3px] border-transparent transition-colors duration-150 cursor-pointer"
              >
                <ShieldAlert className="w-4 h-4 shrink-0 text-[#FFAB52]" />
                <span>Complaint to Admin</span>
              </button>
            )}
          </div>

          {/* Mobile collapsible nav */}
          {mobileNavOpen && (
            <div className="lg:hidden pb-3 pt-1 border-t border-white/15 flex flex-col gap-1">
              {navItems.map((item) => {
                const Icon = item.icon;
                const isActive = activeNavId === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => {
                      onSelectNav(item.id);
                      setMobileNavOpen(false);
                    }}
                    aria-current={isActive ? 'page' : undefined}
                    className={`w-full px-3 py-2.5 rounded-[6px] flex items-center justify-between text-[14px] font-medium cursor-pointer ${
                      isActive
                        ? 'bg-[#175999] text-white border-l-[3px] border-[#FFAB52]'
                        : 'text-[#E8EEF5] hover:bg-[#164C7E]'
                    }`}
                  >
                    <span className="inline-flex items-center gap-2">
                      <Icon className="w-4 h-4 shrink-0" />
                      <span>{item.label}</span>
                    </span>
                    {item.badge !== undefined && item.badge > 0 && (
                      <span className="px-2 py-0.5 rounded-full bg-white text-[#10365B] text-[11px] font-semibold sa-tabular">
                        {item.badge}
                      </span>
                    )}
                  </button>
                );
              })}
              {isAuthenticated && sourcePortal !== 'security-auditor' && (
                <button
                  type="button"
                  onClick={() => {
                    setMobileNavOpen(false);
                    setComplaintOpen(true);
                  }}
                  className="w-full px-3 py-2.5 rounded-[6px] flex items-center justify-between text-[14px] font-medium text-[#FFE4C4] hover:bg-[#164C7E] cursor-pointer"
                >
                  <span className="inline-flex items-center gap-2">
                    <ShieldAlert className="w-4 h-4 shrink-0 text-[#FFAB52]" />
                    <span>Complaint to Admin</span>
                  </span>
                </button>
              )}
            </div>
          )}
        </div>
      </nav>
      <AdminComplaintModal
        isOpen={complaintOpen}
        onClose={() => setComplaintOpen(false)}
        sourcePortal={sourcePortal}
      />
    </>
  );
};

interface PortalFooterProps {
  navLinks: PortalFooterLink[];
}

export const PortalFooter: React.FC<PortalFooterProps> = ({ navLinks }) => {
  return (
    <footer className="mt-auto w-full">
      {/* 3px Tricolour Top Accent */}
      <div className="grid grid-cols-3 h-[3px] w-full" aria-hidden="true">
        <div className="bg-[#FFAB52]" />
        <div className="bg-white" />
        <div className="bg-[#13804D]" />
      </div>

      {/* Main Deep Navy Footer */}
      <div className="bg-[#102D49] text-[#D7E6F5] py-9 sm:py-11">
        <div className="max-w-[1600px] mx-auto px-4 sm:px-6 lg:px-8">
          <div className="grid grid-cols-1 md:grid-cols-12 gap-8 lg:gap-10">
            {/* Column 1 (40%) — DRISHTI */}
            <div className="md:col-span-5 space-y-3">
              <div className="flex items-center gap-3">
                <img
                  src="/logo.svg"
                  alt="DRISHTI"
                  width={38}
                  height={38}
                  className="w-9 h-9 rounded-[8px] border border-white/15 shrink-0"
                />
                <div>
                  <div className="text-[18px] font-bold text-white leading-tight">
                    DRISHTI
                  </div>
                  <div className="text-[13px] text-[#99D9FA] font-medium">
                    Team Netravyuh · C4I Surveillance Platform
                  </div>
                </div>
              </div>
              <p className="text-[15px] text-[#D7E6F5] leading-[1.6] max-w-md">
                Dynamic Real-Time Intelligence &amp; Surveillance for Holistic Threat
                Identification. Designed to support camera monitoring, incident verification and
                security investigations through a connected operational environment.
              </p>
            </div>

            {/* Column 2 (25%) — Navigation */}
            <div className="md:col-span-3 space-y-3">
              <h3 className="text-[17px] font-semibold text-white">Navigation</h3>
              <ul className="space-y-2 text-[15px] leading-[1.6]">
                {navLinks.map((link) => (
                  <li key={link.label}>
                    {link.onClick ? (
                      <button
                        type="button"
                        onClick={link.onClick}
                        className="text-[#D7E6F5] hover:text-[#99D9FA] transition-colors cursor-pointer text-left"
                      >
                        {link.label}
                      </button>
                    ) : (
                      <a
                        href={link.href || '#'}
                        className="text-[#D7E6F5] hover:text-[#99D9FA] transition-colors"
                      >
                        {link.label}
                      </a>
                    )}
                  </li>
                ))}
              </ul>
            </div>

            {/* Column 3 (35%) — Programme & Architecture */}
            <div className="md:col-span-4 space-y-3">
              <h3 className="text-[17px] font-semibold text-white">
                Programme &amp; architecture
              </h3>
              <ul className="space-y-2 text-[15px] text-[#D7E6F5] leading-[1.6]">
                <li>SEVA FIRST Innovation Challenge 2026</li>
                <li>Thapar Institute of Engineering &amp; Technology (TIET)</li>
                <li>
                  <a
                    href="https://github.com/aryxan/DRISHTI"
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1.5 text-[#99D9FA] hover:underline"
                  >
                    <span>github.com/aryxan/DRISHTI</span>
                    <span aria-hidden="true">↗</span>
                  </a>
                </li>
              </ul>
            </div>
          </div>
        </div>
      </div>

      {/* Bottom Copyright Strip */}
      <div className="bg-[#0A2036] text-[#D7E6F5] border-t border-white/15 py-3.5">
        <div className="max-w-[1600px] mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between gap-2 text-[13px]">
          <p>© {new Date().getFullYear()} Team Netravyuh · DRISHTI</p>
          <p>Thapar Institute of Engineering &amp; Technology, Patiala</p>
        </div>
      </div>
    </footer>
  );
};
