import { useLayoutEffect, useRef } from 'react';
import { createPortal } from 'react-dom';
import { PORTAL_CATALOG, type DashboardPortal } from '../types/auth';
import './loading.css';

interface LoadingProps {
  visible: boolean;
  portal?: DashboardPortal;
  label?: string;
  compact?: boolean;
}

export function DrishtiLoadingOverlay({ visible, ...props }: LoadingProps) {
  return visible ? createPortal(<LoadingPanel {...props} />, document.body) : null;
}

function LoadingPanel({ portal, label, compact }: Omit<LoadingProps, 'visible'>) {
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);

  const title = portal ? PORTAL_CATALOG[portal].badgeLabel : 'Surveillance & Intelligence';
  const activity = label ?? (portal ? 'Opening your workspace…' : 'Loading DRISHTI…');

  return (
    <dialog
      ref={ref}
      className={compact ? 'dr-load dr-load-small' : 'dr-load'}
      aria-label={title}
      onCancel={(event) => event.preventDefault()}
    >
      {!compact && <div className="dr-load-city" aria-hidden />}
      <div className="dr-load-content">
        <div className="dr-load-brand">
          <img src="/logo.svg" alt="" width="52" height="52" />
          DRISHTI
        </div>
        {!compact && <h1>{title}</h1>}
        <div className="dr-load-track" aria-hidden />
        <p role="status" aria-live="polite">{activity}</p>
      </div>
      {!compact && (
        <div className="dr-load-credit">
          <strong>Team Netravyuh</strong>
          <span>Thapar Institute of Engineering &amp; Technology, Patiala</span>
        </div>
      )}
    </dialog>
  );
}
