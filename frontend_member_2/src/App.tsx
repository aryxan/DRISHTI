import { lazy, Suspense, useEffect, useState } from 'react';
const Investigation = lazy(() => import('./Investigation'));
const LandingPage = lazy(() => import('./components/LandingPage').then(m => ({ default: m.LandingPage })));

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

  return (
    <Suspense fallback={<div role="status">Loading DRISHTI…</div>}>
      {entered ? <Investigation /> : <LandingPage onAuthenticated={handleAuthenticated} />}
    </Suspense>
  );
}

export default App;
