import { useState } from 'react';
import { RefreshCw } from 'lucide-react';

declare const __DRISHTI_BUILD__: {
  version: string;
  commit: string | null;
  updated: string;
  built: string;
  timestampLabel: string;
};

const release = __DRISHTI_BUILD__;
const timestamp = new Intl.DateTimeFormat('en-GB', {
  day: '2-digit',
  month: 'short',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
  timeZone: 'Asia/Kolkata',
}).format(new Date(release.updated));

export function ReleaseInfo() {
  const [state, setState] = useState<'idle' | 'checking' | 'current' | 'changed' | 'error'>('idle');

  async function check() {
    setState('checking');
    try {
      const response = await fetch('/version.json', {
        cache: 'no-store',
        signal: AbortSignal.timeout(8000),
      });
      if (!response.ok) throw new Error();
      const deployed = await response.json();
      if (!deployed?.version || !deployed.built) throw new Error();
      setState(
        deployed.built === release.built &&
          deployed.commit === release.commit &&
          deployed.version === release.version
          ? 'current'
          : 'changed',
      );
    } catch {
      setState('error');
    }
  }

  return (
    <div className="flex flex-wrap items-center justify-center gap-x-3 gap-y-1 text-[13px] tabular-nums">
      <span className="inline-flex items-center gap-2">
        <a
          className="font-semibold text-white hover:underline"
          href="https://github.com/aryxan/DRISHTI/blob/command-center/docs/PORTAL_VERSIONS.md"
          target="_blank"
          rel="noreferrer"
          title="View portal version history"
        >
          v{release.version}
        </a>
        {release.commit && (
          <a
            className="font-mono text-[#B8D3E9] hover:underline"
            href={`https://github.com/aryxan/DRISHTI/commit/${release.commit}`}
            target="_blank"
            rel="noreferrer"
            title="View this commit on GitHub"
          >
            {release.commit.slice(0, 7)}
          </a>
        )}
      </span>
      <span>
        {release.timestampLabel} <time dateTime={release.updated}>{timestamp} IST</time>
      </span>
      <span role="status">
        <button
          type="button"
          disabled={state === 'checking'}
          className="inline-flex min-h-8 cursor-pointer items-center gap-1.5 rounded border border-white/25 px-2.5 text-xs font-medium text-white hover:bg-white/10 focus-visible:outline-2"
          onClick={state === 'changed' ? () => window.location.reload() : check}
        >
          <RefreshCw
            size={13}
            aria-hidden
            className={state === 'checking' ? 'motion-safe:animate-spin' : ''}
          />
          {
            {
              idle: 'Check for updates',
              checking: 'Checking…',
              current: 'Matches live site',
              changed: 'Site changed · Reload',
              error: 'Check failed · Retry',
            }[state]
          }
        </button>
      </span>
    </div>
  );
}
