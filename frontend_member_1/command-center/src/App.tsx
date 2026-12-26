import { useEffect, useState } from 'react';
import { AuthProvider } from './context/AuthContext';
import { CommandCenterProvider } from './context/CommandCenterContext';
import { AppShell } from './components/AppShell';
import { LandingPage } from './components/LandingPage';

const LANDING_VERIFIED_KEY = 'drishti_landing_verified';

function isCommandCenterRoute(): boolean {
  if (typeof window === 'undefined') return false;
  const verified = window.sessionStorage.getItem(LANDING_VERIFIED_KEY) === 'true';
  return verified && window.location.pathname.startsWith('/command-center');
}

export function App() {
  const [entered, setEntered] = useState<boolean>(isCommandCenterRoute);

  useEffect(() => {
    const onPopState = () => {
      setEntered(isCommandCenterRoute());
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  const handleAuthenticated = () => {
    window.sessionStorage.setItem(LANDING_VERIFIED_KEY, 'true');
    if (!window.location.pathname.startsWith('/command-center')) {
      window.history.pushState({}, '', '/command-center');
    }
    setEntered(true);
  };

  return (
    <AuthProvider>
      {entered ? (
        <CommandCenterProvider>
          <AppShell />
        </CommandCenterProvider>
      ) : (
        <LandingPage onAuthenticated={handleAuthenticated} />
      )}
    </AuthProvider>
  );
}

export default App;
