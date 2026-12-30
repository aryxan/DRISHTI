import React from 'react';

interface DrishtiLoadingOverlayProps {
  visible: boolean;
  label?: string;
}

export const DrishtiLoadingOverlay: React.FC<DrishtiLoadingOverlayProps> = ({
  visible,
  label = 'Loading DRISHTI...',
}) => {
  if (!visible) return null;

  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed inset-0 z-[100] flex flex-col items-center justify-center bg-slate-950/35 backdrop-blur-md"
    >
      <div className="relative flex items-center justify-center w-24 h-24">
        <div className="absolute inset-0 rounded-full border-2 border-[#1D4ED8]/30 border-t-[#1D4ED8] animate-spin" />
        <img
          src="/logo.svg"
          alt="DRISHTI"
          className="w-14 h-14 rounded-2xl shadow-lg animate-spin"
          style={{ animationDuration: '2.4s' }}
        />
      </div>
      <p className="mt-4 px-4 py-1.5 rounded-full bg-white/90 border border-slate-200 text-xs font-mono font-semibold text-[#0F172A] shadow-sm tracking-wider uppercase">
        {label}
      </p>
    </div>
  );
};
