import { lazy, Suspense } from 'react';
const ComplaintDesk = lazy(() => import('./ComplaintDesk'));

export function AuditorComplaintsPanel({ revision }: { revision: number }) {
  return (
    <Suspense fallback={<p role="status">Opening complaint queue…</p>}>
      <ComplaintDesk revision={revision} />
    </Suspense>
  );
}
