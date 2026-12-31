import { ChevronRight, LogOut, Monitor, ScanSearch, ShieldCheck } from 'lucide-react';
import { PORTAL_CATALOG, type DashboardPortal, type UserSession } from '../types/auth';
import { ThemeToggle } from './ThemeToggle';
import './portal-chooser.css';

interface PortalChooserProps {
  user: UserSession;
  portals: DashboardPortal[];
  onSelectPortal: (portal: DashboardPortal) => void;
  onLogout: () => void;
}

const options = {
  'command-center': { Icon: Monitor, summary: 'Monitor live cameras and coordinate incident response.' },
  'ai-portal': { Icon: ScanSearch, summary: 'Review evidence and analyse incident timelines with AI.' },
  'security-auditor': { Icon: ShieldCheck, summary: 'Manage access, review sign-ins and inspect audit logs.' },
} satisfies Record<DashboardPortal, { Icon: typeof Monitor; summary: string }>;

export function PortalChooser({ user, portals, onSelectPortal, onLogout }: PortalChooserProps) {
  return (
    <main className="portal-choice" aria-labelledby="choice-title">
      <section>
        <div className="choice-brand">
          <img src="/logo.svg" width="32" height="32" alt="" />
          DRISHTI
          <ThemeToggle />
        </div>
        <div className="choice-body">
          <h1 id="choice-title">Select a portal</h1>
          <p>Your account has access to the following portals.</p>
          <ul>
            {portals.map((id) => {
              const { Icon, summary } = options[id];
              return (
                <li key={id}>
                  <button
                    type="button"
                    onClick={() => onSelectPortal(id)}
                    aria-labelledby={id + '-name'}
                    aria-describedby={id + '-summary'}
                  >
                    <span className="choice-icon"><Icon size={22} strokeWidth={1.75} aria-hidden /></span>
                    <span>
                      <strong id={id + '-name'}>{PORTAL_CATALOG[id].label}</strong>
                      <span id={id + '-summary'}>{summary}</span>
                    </span>
                    <ChevronRight size={19} aria-hidden />
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
        <div className="choice-account">
          <div>
            Signed in as <strong>{user.display_name || user.username}</strong>
            {user.email && user.email !== user.display_name && <span>{user.email}</span>}
          </div>
          <button type="button" onClick={onLogout}><LogOut size={16} aria-hidden />Sign out</button>
        </div>
      </section>
    </main>
  );
}
