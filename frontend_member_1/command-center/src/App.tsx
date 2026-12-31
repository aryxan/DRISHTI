import { Suspense, lazy, useEffect, useState } from 'react';
import { AuthProvider, SELECTED_PORTAL_KEY, useAuth } from './context/AuthContext';
import { CommandCenterProvider } from './context/CommandCenterContext';
import { LandingPage } from './components/LandingPage';
import { PortalChooser } from './components/PortalChooser';
import { AuthenticatorEnrollmentGate } from './components/AuthenticatorEnrollmentGate';
import { DrishtiLoadingOverlay } from './components/DrishtiLoadingOverlay';
import { getAllowedDashboards, type DashboardPortal } from './types/auth';

const AI_PORTAL_URL =
  (import.meta.env.VITE_AI_PORTAL_URL as string | undefined)?.trim() ||
  'http://127.0.0.1:3001/ai-intelligence';

const AppShell = lazy(() =>
  import('./components/AppShell').then((m) => ({ default: m.AppShell }))
);
const SecurityAuditorShell = lazy(() =>
  import('./components/SecurityAuditorShell').then((m) => ({
    default: m.SecurityAuditorShell,
  }))
);

function AppRouter() {
  const { user, restoring, logout, updateUserProfile } = useAuth();
  const isEntered = Boolean(user);
  const allowedDashboards = getAllowedDashboards(user);
  const [selectedPortal, setSelectedPortal] = useState<DashboardPortal | null>(() => {
    if (typeof window === 'undefined') return null;
    const saved = window.sessionStorage.getItem(SELECTED_PORTAL_KEY);
    if (saved === 'command-center' || saved === 'security-auditor' || saved === 'ai-portal') {
      return saved;
    }
    return null;
  });

  useEffect(() => {
    if (!isEntered) {
      setSelectedPortal(null);
      return;
    }
    if (selectedPortal && !allowedDashboards.includes(selectedPortal)) {
      window.sessionStorage.removeItem(SELECTED_PORTAL_KEY);
      setSelectedPortal(null);
    }
  }, [isEntered, selectedPortal, allowedDashboards]);

  const handleSelectPortal = (portal: DashboardPortal) => {
    window.sessionStorage.setItem(SELECTED_PORTAL_KEY, portal);
    setSelectedPortal(portal);
    if (portal === 'ai-portal') {
      window.location.assign(AI_PORTAL_URL);
      return;
    }
    const nextPath = portal === 'security-auditor' ? '/security-auditor' : '/command-center';
    window.history.replaceState({}, '', nextPath);
  };

  const needsTotpSetup = isEntered && Boolean(user) && !user?.totp_enabled;

  const singlePortalRedirect =
    isEntered &&
    !needsTotpSetup &&
    allowedDashboards.length === 1 &&
    allowedDashboards[0] === 'ai-portal';

  useEffect(() => {
    if (singlePortalRedirect) {
      window.location.assign(AI_PORTAL_URL);
    }
  }, [singlePortalRedirect]);

  const needsPortalChoice =
    isEntered &&
    !needsTotpSetup &&
    allowedDashboards.length > 1 &&
    (!selectedPortal || !allowedDashboards.includes(selectedPortal));

  const requestedPath =
    typeof window !== 'undefined' ? window.location.pathname : '';

  let activePortal: DashboardPortal = 'command-center';
  if (selectedPortal && allowedDashboards.includes(selectedPortal)) {
    activePortal = selectedPortal;
  } else if (
    requestedPath.startsWith('/security-auditor') &&
    allowedDashboards.includes('security-auditor')
  ) {
    activePortal = 'security-auditor';
  } else if (
    requestedPath.startsWith('/command-center') &&
    allowedDashboards.includes('command-center')
  ) {
    activePortal = 'command-center';
  } else if (
    (user?.role === 'ADMIN' && allowedDashboards.includes('security-auditor')) ||
    (allowedDashboards.includes('security-auditor') &&
      !allowedDashboards.includes('command-center'))
  ) {
    activePortal = 'security-auditor';
  } else {
    activePortal = 'command-center';
  }

  const targetPath =
    activePortal === 'security-auditor' ? '/security-auditor' : '/command-center';

  useEffect(() => {
    if (
      isEntered &&
      !needsTotpSetup &&
      !needsPortalChoice &&
      activePortal !== 'ai-portal' &&
      !window.location.pathname.startsWith(targetPath)
    ) {
      window.history.replaceState({}, '', targetPath);
    }
  }, [isEntered, needsTotpSetup, needsPortalChoice, activePortal, targetPath]);

  if (restoring) return <DrishtiLoadingOverlay visible label="Restoring your workspace…" />;
  if (!isEntered) return <LandingPage />;
  if (needsTotpSetup && user) {
    return (
      <AuthenticatorEnrollmentGate
        user={user}
        onEnrolled={() => updateUserProfile({ totp_enabled: true })}
        onLogout={logout}
      />
    );
  }
  if (singlePortalRedirect) {
    return <DrishtiLoadingOverlay visible label="Opening AI Investigation Portal…" />;
  }
  if (needsPortalChoice && user) {
    return (
      <PortalChooser
        user={user}
        portals={allowedDashboards}
        onSelectPortal={handleSelectPortal}
        onLogout={logout}
      />
    );
  }

  if (activePortal === 'security-auditor') {
    return (
      <Suspense fallback={<DrishtiLoadingOverlay visible={true} label="Restoring your workspace…" />}>
        <SecurityAuditorShell />
      </Suspense>
    );
  }

  return (
    <CommandCenterProvider>
      <Suspense fallback={<DrishtiLoadingOverlay visible={true} label="Connecting to the command centre…" />}>
        <AppShell />
      </Suspense>
    </CommandCenterProvider>
  );
}

export function App() {
  return (
    <AuthProvider>
      <AppRouter />
    </AuthProvider>
  );
}

export default App;
