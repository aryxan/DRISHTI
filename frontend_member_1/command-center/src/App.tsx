import { useEffect, useState } from 'react';
import { AuthProvider, useAuth } from './context/AuthContext';
import { CommandCenterProvider } from './context/CommandCenterContext';
import { AppShell } from './components/AppShell';
import { SecurityAuditorShell } from './components/SecurityAuditorShell';
import { LandingPage } from './components/LandingPage';

const LANDING_VERIFIED_KEY = 'drishti_landing_verified';

function AppRouter() {
  const { user } = useAuth();
  const [verified, setVerified] = useState<boolean>(() => {
    if (typeof window === 'undefined') return false;
    return window.sessionStorage.getItem(LANDING_VERIFIED_KEY) === 'true';
  });

  const isEntered = verified && Boolean(user);
  const targetPath = user?.role === 'ADMIN' ? '/security-auditor' : '/command-center';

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

  if (user?.role === 'ADMIN') {
    return <SecurityAuditorShell />;
  }

  return (
    <CommandCenterProvider>
      <AppShell />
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
