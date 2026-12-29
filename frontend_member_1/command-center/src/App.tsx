import { useEffect, useState } from 'react';
import { AuthProvider } from './context/AuthContext';
import { CommandCenterProvider } from './context/CommandCenterContext';
import { AppShell } from './components/AppShell';
import { SecurityAuditorShell } from './components/SecurityAuditorShell';
import { LandingPage } from './components/LandingPage';

const LANDING_VERIFIED_KEY = 'drishti_landing_verified';

type ActivePortal = 'auditor' | 'command-center' | null;

function resolveActivePortal(): ActivePortal {
  if (typeof window === 'undefined') return null;
  const verified = window.sessionStorage.getItem(LANDING_VERIFIED_KEY) === 'true';
  if (!verified) return null;
  if (window.location.pathname.startsWith('/command-center')) {
    return 'command-center';
  }
  if (window.location.pathname.startsWith('/security-auditor')) {
    return 'auditor';
  }
  return null;
}

export function App() {
  const [portal, setPortal] = useState<ActivePortal>(resolveActivePortal);

  useEffect(() => {
    const onPopState = () => {
      setPortal(resolveActivePortal());
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  const navigatePortal = (nextPortal: 'auditor' | 'command-center') => {
    const targetPath = nextPortal === 'command-center' ? '/command-center' : '/security-auditor';
    if (!window.location.pathname.startsWith(targetPath)) {
      window.history.pushState({}, '', targetPath);
    }
    setPortal(nextPortal);
  };

  const handleAuthenticated = () => {
    window.sessionStorage.setItem(LANDING_VERIFIED_KEY, 'true');
    const target: 'auditor' | 'command-center' = window.location.pathname.startsWith(
      '/command-center'
    )
      ? 'command-center'
      : 'auditor';
    navigatePortal(target);
  };

  return (
    <AuthProvider>
      {portal === 'command-center' ? (
        <CommandCenterProvider>
          <AppShell onOpenSecurityAuditor={() => navigatePortal('auditor')} />
        </CommandCenterProvider>
      ) : portal === 'auditor' ? (
        <SecurityAuditorShell onOpenCommandCenter={() => navigatePortal('command-center')} />
      ) : (
        <LandingPage onAuthenticated={handleAuthenticated} />
      )}
    </AuthProvider>
  );
}

export default App;
