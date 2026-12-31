import { Suspense, lazy, useEffect, useState } from 'react';
import { AuthProvider, SELECTED_PORTAL_KEY, useAuth } from './context/AuthContext';
import { DrishtiLoadingOverlay } from './components/DrishtiLoadingOverlay';
import { getAllowedDashboards, PORTAL_CATALOG, type DashboardPortal } from './types/auth';

const LandingPage = lazy(() => import('./components/LandingPage').then(m => ({ default: m.LandingPage })));
const PortalChooser = lazy(() => import('./components/PortalChooser').then(m => ({ default: m.PortalChooser })));
const Enrollment = lazy(() => import('./components/AuthenticatorEnrollmentGate').then(m => ({ default: m.AuthenticatorEnrollmentGate })));
const portals = {
  'command-center': lazy(() => import('./CommandPortal')),
  'security-auditor': lazy(() => import('./components/SecurityAuditorShell').then(m => ({ default: m.SecurityAuditorShell }))),
  'ai-portal': lazy(() => import('./ai/Investigation')),
};

function AppRouter() {
  const { user, restoring, logout, updateUserProfile } = useAuth();
  const allowed = getAllowedDashboards(user);
  const [saved, setSaved] = useState(() => sessionStorage.getItem(SELECTED_PORTAL_KEY));
  const active = allowed.length === 1 ? allowed[0] : allowed.find(id => id === saved);
  const ready = !restoring && user?.totp_enabled;

  useEffect(() => {
    if (restoring) return;
    if (!user || (saved && !allowed.some(id => id === saved))) {
      sessionStorage.removeItem(SELECTED_PORTAL_KEY);
      setSaved(null);
    }
    if (ready && active) {
      const path = PORTAL_CATALOG[active].path;
      if (window.location.pathname !== path) window.history.replaceState({}, '', path);
    }
  }, [restoring, user, saved, allowed, ready, active]);

  if (restoring) return <DrishtiLoadingOverlay visible label="Restoring your workspace…" />;
  if (!user) return <LandingPage />;
  if (!user.totp_enabled) {
    return <Enrollment user={user} onEnrolled={() => updateUserProfile({ totp_enabled: true })} onLogout={logout} />;
  }
  if (!active) {
    const select = (portal: DashboardPortal) => {
      sessionStorage.setItem(SELECTED_PORTAL_KEY, portal);
      setSaved(portal);
    };
    return <PortalChooser user={user} portals={allowed} onSelectPortal={select} onLogout={logout} />;
  }
  const Portal = portals[active];
  return (
    <Suspense fallback={<DrishtiLoadingOverlay visible portal={active} />}>
      <Portal />
    </Suspense>
  );
}

export function App() {
  return (
    <AuthProvider>
      <Suspense fallback={<DrishtiLoadingOverlay visible />}>
        <AppRouter />
      </Suspense>
    </AuthProvider>
  );
}

export default App;
