import React, { useState, useRef, useEffect } from 'react';
import {
  Activity,
  Clock,
  Globe,
  Search,
  ShieldAlert,
  Sparkles,
  Tag,
  Target,
  X,
} from 'lucide-react';
import { useIntelligence } from '../context/IntelligenceContext';
import { PortalHeader, PortalFooter, type PortalNavItem } from './PortalLayout';
import { ConnectionIndicator } from './ConnectionIndicator';
import { UserMenu } from './UserMenu';
import { LoginModal, type UserRole } from './LoginModal';
import { SystemHealth } from './SystemHealth';
import { IncidentList } from './IncidentList';
import { IncidentDetailPanel } from './IncidentDetailPanel';
import { CitationsModal } from './CitationsModal';
import { AlertToast } from './AlertToast';
import { DrishtiLoadingOverlay } from './DrishtiLoadingOverlay';

export type NavTab = 'overview' | 'spatial' | 'osint' | 'timeline' | 'reasons' | 'threat';

export const AppShell: React.FC = () => {
  const { incidents, selectedIncident, selectIncident, health, isLoading } = useIntelligence();

  const [activeTab, setActiveTab] = useState<NavTab>('overview');
  const [incidentSearch, setIncidentSearch] = useState('');
  const [isSearchOpen, setIsSearchOpen] = useState(false);
  const [isHealthModalOpen, setIsHealthModalOpen] = useState(false);
  const [isLoginModalOpen, setIsLoginModalOpen] = useState(false);

  const [operatorUsername, setOperatorUsername] = useState('operator.b');
  const [operatorRole, setOperatorRole] = useState<UserRole>('ANALYST');
  const [isAuthenticated, setIsAuthenticated] = useState(true);

  const searchBoxRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (searchBoxRef.current && !searchBoxRef.current.contains(event.target as Node)) {
        setIsSearchOpen(false);
      }
    };
    if (isSearchOpen) {
      document.addEventListener('mousedown', handleClickOutside);
    }
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, [isSearchOpen]);

  const matchingIncidents = incidentSearch.trim()
    ? incidents.filter((inc) => {
        const q = incidentSearch.toLowerCase();
        return (
          inc.incident_id.toLowerCase().includes(q) ||
          inc.title.toLowerCase().includes(q) ||
          inc.camera_id.toLowerCase().includes(q) ||
          inc.location_name.toLowerCase().includes(q) ||
          inc.reason_codes.some((r) => r.toLowerCase().includes(q))
        );
      })
    : [];

  const navItems: PortalNavItem[] = [
    {
      id: 'overview',
      label: selectedIncident
        ? `AI Summary & Scores (${selectedIncident.threat_score})`
        : 'AI Summary & Scores',
      icon: Sparkles,
    },
    { id: 'spatial', label: 'Trajectory & Forensics', icon: Target },
    { id: 'osint', label: 'OSINT Context', icon: Globe },
    { id: 'timeline', label: 'Audit Timeline', icon: Clock },
    { id: 'reasons', label: 'Reason Code Tags', icon: Tag },
    { id: 'threat', label: 'Threat Overview', icon: ShieldAlert },
  ];

  const backendHealthy = health?.status === 'healthy';
  const latencyLabel = health?.api_latency_ms != null ? `${health.api_latency_ms} ms` : 'Awaiting data';

  const searchControl = (
    <div ref={searchBoxRef} className="relative hidden md:block w-52 lg:w-64">
      <Search className="w-4 h-4 text-[#465E73] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
      <input
        type="text"
        value={incidentSearch}
        onChange={(e) => {
          setIncidentSearch(e.target.value);
          setIsSearchOpen(true);
        }}
        onFocus={() => {
          if (incidentSearch.trim()) setIsSearchOpen(true);
        }}
        onKeyDown={(e) => {
          if (e.key === 'Escape') {
            setIsSearchOpen(false);
          } else if (e.key === 'Enter' && matchingIncidents.length > 0) {
            selectIncident(matchingIncidents[0].incident_id);
            setIsSearchOpen(false);
          }
        }}
        placeholder="Search incident (ID, camera, tag)..."
        aria-label="Search incidents"
        className="w-full h-9 bg-white border border-[#D9E2EC] focus:border-[#175999] rounded-[6px] pl-9 pr-8 text-[13px] text-[#172C41] placeholder:text-[#6B7F93] focus:outline-none focus:ring-2 focus:ring-[#175999]/15 transition-colors"
      />
      {incidentSearch && (
        <button
          type="button"
          onClick={() => {
            setIncidentSearch('');
            setIsSearchOpen(false);
          }}
          aria-label="Clear incident search"
          className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[#465E73] hover:text-[#172C41] cursor-pointer"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      )}

      {isSearchOpen && incidentSearch.trim() && (
        <div className="absolute left-0 right-0 mt-1.5 bg-white border border-[#D9E2EC] rounded-[8px] shadow-xl py-1.5 z-50 max-h-64 overflow-y-auto">
          {matchingIncidents.length === 0 ? (
            <div className="px-3 py-2 text-[12px] text-[#465E73]">
              No matching incidents
            </div>
          ) : (
            matchingIncidents.map((inc) => (
              <button
                key={inc.incident_id}
                type="button"
                onClick={() => {
                  selectIncident(inc.incident_id);
                  setIncidentSearch(inc.incident_id);
                  setIsSearchOpen(false);
                }}
                className="w-full text-left px-3 py-2 hover:bg-[#F1F6FC] flex items-center justify-between gap-2 transition-colors cursor-pointer"
              >
                <div className="min-w-0">
                  <div className="text-[13px] font-medium text-[#172C41] truncate">
                    {inc.title}
                  </div>
                  <div className="text-[11px] text-[#465E73] truncate">
                    {inc.incident_id} · {inc.camera_id} · {inc.location_name}
                  </div>
                </div>
                <span className="text-[12px] font-semibold text-[#175999] sa-tabular shrink-0">
                  {inc.threat_score}
                </span>
              </button>
            ))
          )}
        </div>
      )}
    </div>
  );

  const healthButton = (
    <button
      type="button"
      onClick={() => setIsHealthModalOpen(true)}
      title={backendHealthy ? `Backend Online (${latencyLabel})` : 'System Telemetry & Health'}
      className="h-8 px-2.5 inline-flex items-center gap-1.5 rounded-[8px] border border-[#D9E2EC] bg-white hover:bg-[#F3F6FA] text-[12px] font-medium text-[#172C41] transition-colors cursor-pointer"
    >
      <Activity className={`w-3.5 h-3.5 ${backendHealthy ? 'text-[#087443]' : 'text-[#925000]'}`} />
      <span className="hidden xl:inline">Diagnostics</span>
    </button>
  );

  return (
    <div className="cc-shell min-h-screen flex flex-col bg-[#F3F6FA] text-[#172C41] selection:bg-[#175999]/15 selection:text-[#175999]">
      <PortalHeader
        moduleName="AI Intelligence Portal"
        navItems={navItems}
        activeNavId={activeTab}
        onSelectNav={(id) => setActiveTab(id as NavTab)}
        searchSlot={searchControl}
        statusActionSlot={healthButton}
        connectionSlot={<ConnectionIndicator />}
        userMenuSlot={
          <UserMenu
            username={operatorUsername}
            role={operatorRole}
            isAuthenticated={isAuthenticated}
            onOpenLogin={() => setIsLoginModalOpen(true)}
            onLogout={() => setIsAuthenticated(false)}
          />
        }
      />

      {/* Main Content (Matches Command Center Max-Width Container) */}
      <main
        id="main-content"
        className="flex-1 w-full max-w-[1600px] mx-auto px-4 sm:px-6 lg:px-8 py-5 sm:py-6 flex flex-col gap-5"
      >
        {/* Active Incidents Queue Trigger & Chosen Incident */}
        <IncidentList />

        {/* Active View Panels */}
        <div className="flex-1 w-full min-w-0">
          <IncidentDetailPanel activeTab={activeTab} />
        </div>
      </main>

      <PortalFooter
        navLinks={[
          { label: 'AI Summary & Scores', onClick: () => setActiveTab('overview') },
          { label: 'Trajectory & Forensics', onClick: () => setActiveTab('spatial') },
          { label: 'OSINT Context', onClick: () => setActiveTab('osint') },
          { label: 'Audit Timeline', onClick: () => setActiveTab('timeline') },
          { label: 'Reason Code Tags', onClick: () => setActiveTab('reasons') },
          { label: 'Threat Overview', onClick: () => setActiveTab('threat') },
          { label: 'Operator Login', onClick: () => setIsLoginModalOpen(true) },
        ]}
      />

      <AlertToast />

      <SystemHealth
        isOpen={isHealthModalOpen}
        onClose={() => setIsHealthModalOpen(false)}
      />
      <CitationsModal />
      <LoginModal
        isOpen={isLoginModalOpen}
        onClose={() => setIsLoginModalOpen(false)}
        username={operatorUsername}
        role={operatorRole}
        onSaveSession={(nextUser, nextRole) => {
          setOperatorUsername(nextUser);
          setOperatorRole(nextRole);
          setIsAuthenticated(true);
        }}
      />

      <DrishtiLoadingOverlay
        visible={isLoading && incidents.length === 0}
        label="Connecting to AI Intelligence Portal…"
      />
    </div>
  );
};
