import React from 'react';
import { useIntelligence } from '../context/IntelligenceContext';
import { AlertCircle, Flame, ShieldAlert, X } from 'lucide-react';

export const AlertToast: React.FC = () => {
  const { toastMessage, dismissToast } = useIntelligence();

  if (!toastMessage) return null;

  const getToastStyle = (type: 'info' | 'success' | 'warning') => {
    switch (type) {
      case 'warning':
        return {
          bg: 'bg-white border-amber-300 text-slate-900 shadow-lg',
          icon: <ShieldAlert className="w-5 h-5 text-amber-600" />,
          title: 'INTELLIGENCE ALERT',
        };
      case 'success':
        return {
          bg: 'bg-white border-emerald-300 text-slate-900 shadow-lg',
          icon: <Flame className="w-5 h-5 text-emerald-600" />,
          title: 'ANALYSIS COMPLETE',
        };
      default:
        return {
          bg: 'bg-white border-slate-300 text-slate-900 shadow-lg',
          icon: <AlertCircle className="w-5 h-5 text-[#1D4ED8]" />,
          title: 'SYSTEM UPDATE',
        };
    }
  };

  const style = getToastStyle(toastMessage.type);

  return (
    <div className="fixed bottom-5 right-5 z-50 flex flex-col gap-2.5 max-w-sm w-full pointer-events-none">
      <div
        className={`pointer-events-auto flex items-start gap-3 p-3.5 rounded-xl border shadow-xl transition-all duration-300 animate-fadeIn ${style.bg}`}
      >
        <div className="shrink-0 mt-0.5">{style.icon}</div>
        <div className="flex-1 min-w-0">
          <div className="flex items-center justify-between gap-2">
            <h5 className="text-xs font-bold font-mono tracking-wide text-slate-900">
              {style.title}
            </h5>
          </div>
          <p className="text-xs mt-1 text-slate-600 leading-snug break-words">
            {toastMessage.text}
          </p>
        </div>
        <button
          onClick={dismissToast}
          className="text-slate-400 hover:text-slate-700 hover:bg-slate-100 p-1 rounded-md transition-colors cursor-pointer"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      </div>
    </div>
  );
};
