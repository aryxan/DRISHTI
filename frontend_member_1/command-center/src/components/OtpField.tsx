import { useEffect, useRef } from 'react';

interface Props {
  describedBy?: string;
  value: string;
  status: 'idle' | 'error' | 'success';
  busy: boolean;
  onChange: (value: string) => void;
  onComplete?: (value: string) => void;
}

// One native input preserves password-manager autofill, paste and keyboard editing.
export function OtpField({ describedBy, value, status, busy, onChange, onComplete }: Props) {
  const field = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (status === 'error') { field.current?.focus(); field.current?.select(); }
  }, [status]);
  return (
    <div className="otp-field" data-status={status}>
      <input ref={field} autoFocus type="text" inputMode="numeric" autoComplete="one-time-code"
        aria-label="Six-digit verification code" aria-describedby={describedBy} aria-invalid={status === 'error'}
        value={value} readOnly={busy || status === 'success'} pattern="[0-9]{6}"
        onFocus={e => e.target.select()}
        onChange={e => {
          const code = e.target.value.replace(/\D/g, '').slice(0, 6);
          if (code === value && status !== 'error') return;
          onChange(code);
          if (code.length === 6) onComplete?.(code);
        }} />
      {Array.from({ length: 6 }, (_, i) => (
        <span key={i} aria-hidden data-active={i === Math.min(value.length, 5)}>{value[i]}</span>
      ))}
    </div>
  );
}
