import { lazy, Suspense } from 'react';
import { useAuth } from '../context/AuthContext';

const ComplaintDesk = lazy(() => import('./ComplaintDesk'));

export function AdminComplaintPanel({
  sourcePortal,
  onOpenAuth,
}: {
  sourcePortal: 'command-center' | 'ai-portal';
  onOpenAuth: () => void;
}) {
  const { isAuthenticated } = useAuth();
  if (!isAuthenticated) return <button onClick={onOpenAuth}>Sign in to view your complaints</button>;
  return (
    <Suspense fallback={<p role="status">Opening complaints…</p>}>
      <ComplaintDesk sourcePortal={sourcePortal} />
    </Suspense>
  );
}
