import React, { useState } from 'react';
import GlassSurface, { GlassGroup } from './reactbits/GlassSurface';
import { CurrentTime } from './CurrentTime';
import { UserMenu } from './UserMenu';
import { LoginModal } from './LoginModal';
import { SiteFooter } from './SiteFooter';
import { SecurityAuditorView, type AuditorSubTab } from './SecurityAuditorView';
import { ArrowUpRight, KeyRound, ShieldAlert, ShieldCheck, UserCheck } from 'lucide-react';

interface SecurityAuditorShellProps {
  onOpenCommandCenter?: () => void;
}

export const SecurityAuditorShell: React.FC<SecurityAuditorShellProps> = ({
  onOpenCommandCenter,
}) => {
  const [activeTab, setActiveTab] = useState<AuditorSubTab>('users');
  const [isLoginModalOpen, setIsLoginModalOpen] = useState(false);

  const navItems: { id: AuditorSubTab; label: string; icon: typeof UserCheck }[] = [
    { id: 'users', label: 'User & Credential Registry', icon: UserCheck },
    { id: 'attempts', label: 'Malicious & Failed Logins', icon: ShieldAlert },
    { id: 'audit', label: 'Audit Trail', icon: KeyRound },
  ];

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A] flex flex-col font-sans selection:bg-[#1D4ED8]/15 selection:text-[#1D4ED8]">
      {/* Top GlassSurface Navigation Bar */}
      <header className="px-4 md:px-6 py-3 sticky top-0 z-30 bg-[#F8FAFC]/80 backdrop-blur-md border-b border-slate-200/70">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <GlassGroup
            merge={16}
            frost={10}
            refraction={1}
            depth={20}
            zoom={1}
            dispersion={0}
            shine={1}
            lightAngle={315}
            shadow={0.5}
            saturation={1}
            brightness={1}
            followPointer
            style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 12 }}
          >
            <GlassSurface
              width={235}
              height={58}
              borderRadius={29}
              tint="#ffffff"
              tintOpacity={0.72}
              elasticity={0.85}
              adaptive={false}
            >
              <div className="w-full h-full px-4 flex items-center justify-between gap-2.5">
                <div className="flex items-center gap-2.5 min-w-0">
                  <img
                    src="/logo.svg"
                    alt="DRISHTI Logo"
                    className="w-7 h-7 rounded-lg shadow-xs shrink-0"
                  />
                  <div className="min-w-0">
                    <div className="text-xs font-bold tracking-wider text-[#0F172A] font-heading uppercase leading-tight">
                      DRISHTI
                    </div>
                    <div className="text-[10px] text-[#1D4ED8] font-semibold leading-tight truncate">
                      Security Auditor
                    </div>
                  </div>
                </div>
                <span
                  title="SOC Security Auditor Active"
                  className="p-1.5 rounded-full bg-emerald-50 border border-emerald-200 shrink-0"
                >
                  <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
                </span>
              </div>
            </GlassSurface>

            <GlassSurface
              width="auto"
              height={58}
              borderRadius={29}
              tint="#ffffff"
              tintOpacity={0.72}
              elasticity={0.65}
              adaptive={false}
            >
              <nav
                aria-label="Security Auditor navigation"
                className="h-full px-2.5 flex items-center gap-1 overflow-x-auto no-scrollbar"
              >
                {navItems.map((item) => {
                  const Icon = item.icon;
                  const isActive = activeTab === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => setActiveTab(item.id)}
                      className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full text-xs font-medium whitespace-nowrap transition-all cursor-pointer ${
                        isActive
                          ? 'bg-[#1D4ED8] text-white font-bold shadow-[0_4px_12px_rgba(29,78,216,0.28)]'
                          : 'text-slate-700 hover:text-[#0F172A] hover:bg-slate-900/5'
                      }`}
                    >
                      <Icon className="w-3.5 h-3.5 shrink-0" />
                      <span>{item.label}</span>
                    </button>
                  );
                })}
              </nav>
            </GlassSurface>
          </GlassGroup>

          {/* Right Controls */}
          <div className="flex items-center gap-2.5 flex-wrap">
            {onOpenCommandCenter && (
              <button
                type="button"
                onClick={onOpenCommandCenter}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-full bg-white border border-slate-200 hover:bg-slate-100 text-xs font-mono font-semibold text-[#0F172A] shadow-2xs cursor-pointer transition-colors"
              >
                Command Center
                <ArrowUpRight className="w-3.5 h-3.5 text-[#1D4ED8]" />
              </button>
            )}
            <CurrentTime />
            <UserMenu onOpenLogin={() => setIsLoginModalOpen(true)} />
          </div>
        </div>
      </header>

      {/* Main Content */}
      <div className="flex-1 flex flex-col max-w-[1600px] w-full mx-auto px-4 md:px-6 py-5">
        <main className="flex-1">
          <SecurityAuditorView
            activeTab={activeTab}
            onTabChange={setActiveTab}
            onOpenAuth={() => setIsLoginModalOpen(true)}
          />
        </main>

        <SiteFooter
          onOperatorLogin={() => setIsLoginModalOpen(true)}
          navLinks={[
            { label: 'User & Credential Registry', onClick: () => setActiveTab('users') },
            { label: 'Malicious & Failed Logins', onClick: () => setActiveTab('attempts') },
            { label: 'Audit Trail', onClick: () => setActiveTab('audit') },
          ]}
        />
      </div>

      <LoginModal
        isOpen={isLoginModalOpen}
        onClose={() => setIsLoginModalOpen(false)}
      />
    </div>
  );
};
