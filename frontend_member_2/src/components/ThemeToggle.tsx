import { useEffect, useState } from 'react';
import { Moon, Sun } from 'lucide-react';

export function ThemeToggle() {
  const [dark, setDark] = useState(
    typeof document !== 'undefined' && document.documentElement.dataset.theme === 'dark'
  );
  useEffect(() => {
    const sync = (event: StorageEvent) => {
      if (event.key === 'drishti_theme') {
        document.documentElement.dataset.theme = event.newValue || 'light';
        setDark(event.newValue === 'dark');
      }
    };
    window.addEventListener('storage', sync);
    return () => window.removeEventListener('storage', sync);
  }, []);
  const Icon = dark ? Sun : Moon;
  return (
    <button
      type="button"
      aria-label="Dark mode"
      aria-pressed={dark}
      title={dark ? 'Use light mode' : 'Use dark mode'}
      className="inline-flex items-center gap-1.5 rounded border border-current/30 px-2 py-1 text-xs font-semibold cursor-pointer hover:underline"
      onClick={() => {
        const theme = dark ? 'light' : 'dark';
        document.documentElement.dataset.theme = theme;
        setDark(!dark);
        localStorage.setItem('drishti_theme', theme);
      }}
    >
      <Icon size={14} aria-hidden />
      <span className="hidden sm:inline">{dark ? 'Light mode' : 'Dark mode'}</span>
    </button>
  );
}
