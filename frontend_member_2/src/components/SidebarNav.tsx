import React, { useState } from 'react';
import { Sparkles, Target, Globe, Clock, Tag, Radio, ShieldAlert, Activity, Menu } from 'lucide-react';
import { useIntelligence } from '../context/IntelligenceContext';

export type NavTab = 'overview' | 'spatial' | 'osint' | 'timeline' | 'reasons' | 'threat';

interface SidebarNavProps {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
}

export const SidebarNav: React.FC<SidebarNavProps> = ({ activeTab, onSelectTab }) => {
  const { selectedIncident, osintContextByIncident, tracksByIncident, timelineByIncident } = useIntelligence();
  const [isCollapsed, setIsCollapsed] = useState(false);

  const osintCount = selectedIncident ? (osintContextByIncident[selectedIncident.incident_id]?.cards.length || 0) : 0;
  const tracksCount = selectedIncident ? (tracksByIncident[selectedIncident.incident_id]?.length || 0) : 0;
  const timelineCount = selectedIncident ? (timelineByIncident[selectedIncident.incident_id]?.length || 0) : 0;
  const reasonCount = selectedIncident ? (selectedIncident.reason_codes.length || 0) : 0;

  const navItems = [
    {
      id: 'overview' as NavTab,
      label: selectedIncident ? `AI Summary & Scores (${selectedIncident.threat_score})` : 'AI Summary & Scores',
      icon: Sparkles,
      badge: undefined
    },
    {
      id: 'spatial' as NavTab,
      label: 'Trajectory & Forensics',
      icon: Target,
      badge: `${tracksCount}`
    },
    {
      id: 'osint' as NavTab,
      label: 'OSINT Context',
      icon: Globe,
      badge: `${osintCount}`
    },
    {
      id: 'timeline' as NavTab,
      label: 'Audit Timeline',
      icon: Clock,
      badge: `${timelineCount}`
    },
    {
      id: 'reasons' as NavTab,
      label: 'Reason Code Tags',
      icon: Tag,
      badge: `${reasonCount}`
    },
    {
      id: 'threat' as NavTab,
      label: 'Threat Overview',
      icon: ShieldAlert,
      badge: selectedIncident ? selectedIncident.severity.toUpperCase() : undefined
    }
  ];

  return (
    <aside
      className={`bg-white border-r border-slate-200 flex flex-col justify-between shrink-0 sticky top-0 self-start h-screen overflow-y-auto select-none text-slate-700 transition-all duration-300 ease-in-out ${
        isCollapsed ? 'w-[72px] p-3 items-center' : 'w-60 xl:w-64 p-4'
      }`}
    >
      <div className={`flex flex-col gap-6 w-full ${isCollapsed ? 'items-center' : ''}`}>
        {/* Top Brand Header / Toggle Button — Frontend 1 White + Blue Brand Tile Style */}
        <div className={`flex items-center justify-between gap-2.5 w-full ${isCollapsed ? 'justify-center p-0' : 'px-1 py-0.5'}`}>
          <div className="flex items-center gap-2.5 min-w-0">
            <button
              onClick={() => setIsCollapsed(!isCollapsed)}
              className={`rounded-xl bg-blue-600 hover:bg-blue-700 text-white shadow-sm flex items-center justify-center font-bold cursor-pointer transition-all hover:scale-105 active:scale-95 shrink-0 ${
                isCollapsed ? 'p-2.5 ring-4 ring-blue-600/15' : 'p-2'
              }`}
              title={isCollapsed ? 'Click icon to open DRISHTI sidebar' : 'Click icon to close sidebar'}
              aria-label={isCollapsed ? 'Open sidebar' : 'Close sidebar'}
            >
              <Radio className="w-5 h-5 text-white" />
            </button>

            {!isCollapsed && (
              <div className="flex flex-col min-w-0">
                <h1 className="text-sm font-extrabold tracking-wide text-slate-900 uppercase leading-tight">
                  DRISHTI
                </h1>
                <p className="text-[11px] text-slate-500 font-medium truncate leading-tight">
                  AI Intelligence Portal
                </p>
              </div>
            )}
          </div>

          {!isCollapsed && (
            <button
              onClick={() => setIsCollapsed(true)}
              className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition-colors cursor-pointer shrink-0"
              title="Collapse sidebar"
              aria-label="Collapse sidebar"
            >
              <Menu className="w-4 h-4" />
            </button>
          )}
        </div>

        {/* Vertical Navigation Menu — hidden when collapsed, leaving ONLY the icon */}
        {!isCollapsed && (
          <nav className="flex flex-col gap-1.5 w-full animate-fadeIn">
            {navItems.map((item) => {
              const Icon = item.icon;
              const isActive = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  onClick={() => onSelectTab(item.id)}
                  className={`w-full flex items-center justify-between px-3.5 py-2.5 rounded-xl text-xs font-medium transition-all cursor-pointer ${
                    isActive
                      ? 'bg-blue-600 text-white font-semibold shadow-sm'
                      : 'text-slate-600 hover:text-slate-900 hover:bg-slate-100'
                  }`}
                >
                  <div className="flex items-center gap-3 truncate">
                    <Icon className={`w-4 h-4 shrink-0 ${isActive ? 'text-white' : 'text-slate-500'}`} />
                    <span className="truncate">{item.label}</span>
                  </div>

                  {item.badge && (
                    <span
                      className={`text-[10px] px-1.5 py-0.5 rounded-md font-bold ${
                        isActive
                          ? 'bg-blue-500/80 text-white'
                          : 'bg-slate-100 text-slate-600 border border-slate-200'
                      }`}
                    >
                      {item.badge}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>
        )}
      </div>

      {/* Sidebar Footer — hidden when collapsed */}
      {!isCollapsed && (
        <div className="pt-3 border-t border-slate-200 flex flex-col gap-2 w-full animate-fadeIn">
          <div className="flex items-center justify-between text-[10px] text-slate-500 px-1">
            <span className="flex items-center gap-1.5 font-semibold">
              <Activity className="w-3.5 h-3.5 text-emerald-600" />
              AI ENGINE ACTIVE
            </span>
            <span className="font-medium text-slate-400">v2.4.0</span>
          </div>
        </div>
      )}
    </aside>
  );
};

