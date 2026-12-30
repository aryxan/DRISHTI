import { useEffect, useState } from 'react';
import { IntelligenceProvider } from './context/IntelligenceContext';
import { AppShell } from './components/AppShell';
import { LandingPage } from './components/LandingPage';

const LANDING_VERIFIED_KEY = 'drishti_landing_verified';

function isPortalRoute(): boolean {
  if (typeof window === 'undefined') return false;
  const verified = window.sessionStorage.getItem(LANDING_VERIFIED_KEY) === 'true';
  return verified && window.location.pathname.startsWith('/ai-intelligence');
}

export function App() {
  const [entered, setEntered] = useState<boolean>(isPortalRoute);

  useEffect(() => {
    const onPopState = () => {
      setEntered(isPortalRoute());
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  const handleAuthenticated = () => {
    window.sessionStorage.setItem(LANDING_VERIFIED_KEY, 'true');
    if (!window.location.pathname.startsWith('/ai-intelligence')) {
      window.history.pushState({}, '', '/ai-intelligence');
    }
    setEntered(true);
  };

  return entered ? (
    <IntelligenceProvider>
      <AppShell />
    </IntelligenceProvider>
  ) : (
    <LandingPage onAuthenticated={handleAuthenticated} />
  );
}

export default App;
