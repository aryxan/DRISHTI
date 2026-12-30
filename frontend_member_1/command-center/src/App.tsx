import { Suspense, lazy, useEffect, useState } from 'react';
import { AuthProvider, useAuth } from './context/AuthContext';
import { CommandCenterProvider } from './context/CommandCenterContext';
import { LandingPage } from './components/LandingPage';
import { DrishtiLoadingOverlay } from './components/DrishtiLoadingOverlay';
import { getAllowedDashboards, type DashboardPortal } from './types/auth';

const AppShell = lazy(() =>
  import('./components/AppShell').then((m) => ({ default: m.AppShell }))
);
const SecurityAuditorShell = lazy(() =>
  import('./components/SecurityAuditorShell').then((m) => ({
    default: m.SecurityAuditorShell,
  }))
);

const LANDING_VERIFIED_KEY = 'drishti_landing_verified';

function AppRouter() {
  const { user } = useAuth();
  const [verified, setVerified] = useState<boolean>(() => {
    if (typeof window === 'undefined') return false;
    return window.sessionStorage.getItem(LANDING_VERIFIED_KEY) === 'true';
  });

  const isEntered = verified && Boolean(user);
  const allowedDashboards = getAllowedDashboards(user);
  const requestedPath =
    typeof window !== 'undefined' ? window.location.pathname : '';

  let activePortal: DashboardPortal = 'command-center';
  if (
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
    if (isEntered && !window.location.pathname.startsWith(targetPath)) {
      window.history.replaceState({}, '', targetPath);
    }
  }, [isEntered, targetPath]);

  useEffect(() => {
    const onPopState = () => {
      setVerified(window.sessionStorage.getItem(LANDING_VERIFIED_KEY) === 'true');
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  const handleAuthenticated = () => {
    window.sessionStorage.setItem(LANDING_VERIFIED_KEY, 'true');
    setVerified(true);
  };

  if (!isEntered) {
    return <LandingPage onAuthenticated={handleAuthenticated} />;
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
