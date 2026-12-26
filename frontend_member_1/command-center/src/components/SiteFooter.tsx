import React from 'react';
import { motion } from 'motion/react';

interface SiteFooterProps {
  onOperatorLogin?: () => void;
  navLinks?: Array<{ label: string; href?: string; onClick?: () => void }>;
}

const DEFAULT_NAV_LINKS: Array<{ label: string; href?: string; onClick?: () => void }> = [
  { label: 'Platform Showcase', href: '#showcase' },
  { label: 'About Team Netravyuh', href: '#about' },
  { label: 'Development Team', href: '#team' },
];

export const SiteFooter: React.FC<SiteFooterProps> = ({
  onOperatorLogin,
  navLinks = DEFAULT_NAV_LINKS,
}) => {
  return (
    <footer className="bg-black text-slate-300 border-t border-slate-800/90 px-4 sm:px-8 pt-14 pb-8 mt-auto">
      <motion.div
        initial={{ opacity: 0, y: 20 }}
        whileInView={{ opacity: 1, y: 0 }}
        viewport={{ once: true, amount: 0.15 }}
        transition={{ duration: 0.5, ease: 'easeOut' }}
        className="max-w-6xl mx-auto space-y-10"
      >
        <div className="grid grid-cols-1 md:grid-cols-12 gap-8">
          {/* Brand & Mission */}
          <div className="md:col-span-5 space-y-3">
            <div className="flex items-center gap-3">
              <img
                src="/logo.svg"
                alt="DRISHTI Logo"
                className="w-9 h-9 rounded-xl border border-white/10"
              />
              <div>
                <div className="text-sm font-heading font-bold tracking-wider text-white uppercase">
                  DRISHTI
                </div>
                <div className="text-[11px] font-mono text-sky-400">
                  Team Netravyuh • C4I Surveillance Platform
                </div>
              </div>
            </div>
            <p className="text-xs text-slate-400 leading-relaxed max-w-md">
              Dynamic Real-Time Intelligence &amp; Surveillance for Holistic Threat Identification.
              Designed with zero-trust camera security, explainable local AI, and human-in-the-loop
              verification.
            </p>
          </div>

          {/* Navigation */}
          <div className="md:col-span-3 space-y-3">
            <h3 className="text-xs font-mono font-bold uppercase tracking-wider text-white">
              Navigation
            </h3>
            <ul className="space-y-2 text-xs text-slate-400">
              {navLinks.map((item) => (
                <li key={item.label}>
                  {item.onClick ? (
                    <button
                      type="button"
                      onClick={item.onClick}
                      className="hover:text-white transition-colors cursor-pointer"
                    >
                      {item.label}
                    </button>
                  ) : (
                    <a href={item.href} className="hover:text-white transition-colors">
                      {item.label}
                    </a>
                  )}
                </li>
              ))}
              {onOperatorLogin && (
                <li>
                  <button
                    type="button"
                    onClick={onOperatorLogin}
                    className="hover:text-white transition-colors cursor-pointer"
                  >
                    Operator Login
                  </button>
                </li>
              )}
            </ul>
          </div>

          {/* Program & Architecture */}
          <div className="md:col-span-4 space-y-3">
            <h3 className="text-xs font-mono font-bold uppercase tracking-wider text-white">
              Program &amp; Architecture
            </h3>
            <ul className="space-y-2 text-xs text-slate-400">
              <li>SEVA FIRST Innovation Challenge 2026</li>
              <li>Thapar Institute of Engineering &amp; Technology (TIET)</li>
              <li>
                <a
                  href="https://github.com/aryxan/DRISHTI"
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 text-sky-400 hover:text-sky-300 transition-colors"
                >
                  <svg className="w-3.5 h-3.5" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
                    <path d="M12 .5C5.65.5.5 5.65.5 12c0 5.08 3.29 9.39 7.86 10.91.58.11.79-.25.79-.56 0-.28-.01-1.02-.02-2-3.2.69-3.88-1.54-3.88-1.54-.52-1.33-1.28-1.68-1.28-1.68-1.05-.72.08-.7.08-.7 1.16.08 1.77 1.19 1.77 1.19 1.03 1.76 2.7 1.25 3.36.96.1-.75.4-1.25.73-1.54-2.55-.29-5.24-1.28-5.24-5.69 0-1.26.45-2.29 1.19-3.1-.12-.29-.52-1.46.11-3.05 0 0 .97-.31 3.18 1.18a11.1 11.1 0 0 1 5.8 0c2.2-1.49 3.17-1.18 3.17-1.18.63 1.59.23 2.76.11 3.05.74.81 1.19 1.84 1.19 3.1 0 4.42-2.69 5.39-5.25 5.68.41.36.78 1.06.78 2.14 0 1.55-.01 2.79-.01 3.17 0 .31.21.68.8.56A11.51 11.51 0 0 0 23.5 12C23.5 5.65 18.35.5 12 .5Z" />
                  </svg>
                  github.com/aryxan/DRISHTI
                </a>
              </li>
            </ul>
          </div>
        </div>

        <div className="pt-6 border-t border-slate-800/80 flex flex-col sm:flex-row items-center justify-between gap-3 text-[11px] font-mono text-slate-500">
          <p>© {new Date().getFullYear()} Team Netravyuh — DRISHTI. All rights reserved.</p>
          <div className="flex items-center gap-4">
            <span>Zero-Trust Architecture</span>
            <span className="text-slate-700">•</span>
            <span>Human-in-the-Loop Verification</span>
          </div>
        </div>
      </motion.div>
    </footer>
  );
};
