import React from 'react';
import { ArrowRight, BrainCircuit, LogOut, Radar, ShieldCheck } from 'lucide-react';
import { PORTAL_CATALOG, type DashboardPortal, type UserSession } from '../types/auth';

interface PortalChooserProps {
  user: UserSession;
  portals: DashboardPortal[];
  onSelectPortal: (portal: DashboardPortal) => void;
  onLogout: () => void;
}

const PORTAL_ICONS: Record<DashboardPortal, React.ReactNode> = {
  'command-center': <Radar className="w-6 h-6 text-[#1D4ED8]" />,
  'ai-portal': <BrainCircuit className="w-6 h-6 text-[#7C3AED]" />,
  'security-auditor': <ShieldCheck className="w-6 h-6 text-[#0F766E]" />,
};

const PORTAL_ACCENTS: Record<DashboardPortal, string> = {
  'command-center': 'border-[#BFDBFE] hover:border-[#1D4ED8] bg-[#EFF6FF]/60',
  'ai-portal': 'border-[#DDD6FE] hover:border-[#7C3AED] bg-[#F5F3FF]/60',
  'security-auditor': 'border-[#99F6E4] hover:border-[#0F766E] bg-[#F0FDFA]/60',
};

export const PortalChooser: React.FC<PortalChooserProps> = ({
  user,
  portals,
  onSelectPortal,
  onLogout,
}) => {
  return (
    <div className="min-h-screen bg-[#F5F7FA] text-[#0F172A] flex items-center justify-center p-4 sm:p-8">
      <div className="w-full max-w-3xl bg-white border border-[#D9E2EC] rounded-2xl shadow-lg p-6 sm:p-8 space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-[#E2E8F0] pb-5">
          <div className="space-y-1">
            <div className="inline-flex items-center gap-2 px-2.5 py-0.5 rounded-full bg-[#EFF6FF] border border-[#BFDBFE] text-[#1D4ED8] text-[11px] font-mono font-bold uppercase tracking-wider">
              Authenticated Session • Multi-Portal Access
            </div>
            <h1 className="text-2xl font-heading font-bold text-[#0F172A]">
              Choose Your Portal
            </h1>
            <p className="text-sm text-[#475569]">
              Signed in as <span className="font-semibold text-[#0F172A]">{user.display_name}</span>{' '}
              ({user.email || user.username}). Select the DRISHTI workspace you want to open.
            </p>
          </div>

          <button
            type="button"
            onClick={onLogout}
            className="self-start sm:self-auto inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg border border-[#D9E2EC] bg-white hover:bg-[#F8FAFC] text-xs font-medium text-[#334155] cursor-pointer transition-colors"
          >
            <LogOut className="w-3.5 h-3.5" />
            Sign Out
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {portals.map((portalId) => {
            const info = PORTAL_CATALOG[portalId];
            return (
              <button
                key={portalId}
                type="button"
                onClick={() => onSelectPortal(portalId)}
                className={`group text-left rounded-xl border p-5 transition-all cursor-pointer flex flex-col justify-between gap-4 shadow-xs hover:shadow-md ${PORTAL_ACCENTS[portalId]}`}
              >
                <div className="space-y-3">
                  <div className="w-11 h-11 rounded-xl bg-white border border-[#E2E8F0] flex items-center justify-center shadow-2xs">
                    {PORTAL_ICONS[portalId]}
                  </div>
                  <div className="space-y-1">
                    <h2 className="text-base font-heading font-bold text-[#0F172A]">
                      {info.label}
                    </h2>
                    <p className="text-xs text-[#475569] leading-relaxed">
                      {info.description}
                    </p>
                  </div>
                </div>

                <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#1D4ED8] group-hover:translate-x-0.5 transition-transform">
                  Enter {info.label}
                  <ArrowRight className="w-3.5 h-3.5" />
                </div>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
};
