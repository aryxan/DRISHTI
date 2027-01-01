import { Mail, Smartphone } from 'lucide-react';
import { useState } from 'react';
import { OtpField } from './OtpField';
import './identity-challenge.css';

interface ChallengeProps {
  method: 'email_otp' | 'totp';
  target: string;
  fallbackAvailable: boolean;
  busy: boolean;
  status: 'idle' | 'error' | 'success';
  message: string | null;
  value: string;
  onChange: (code: string) => void;
  onVerify: (code: string) => Promise<void>;
  onResend: () => Promise<void>;
  onBack: () => void;
}

export function IdentityChallenge({
  method, target, fallbackAvailable, busy, status, message, value, onChange, onVerify, onResend, onBack,
}: ChallengeProps) {
  const [sending, setSending] = useState(false);
  const app = method === 'totp';
  const Icon = app ? Smartphone : Mail;
  const locked = busy || sending || status === 'success';

  return (
    <form className="identity-check" onSubmit={(event) => {
      event.preventDefault();
      if (!locked && value.length === 6) void onVerify(value);
    }}>
      <div className="identity-symbol" aria-hidden key={method}>
        <Icon size={25} strokeWidth={1.7} />
      </div>
      <h2 id="access-title">Verify your identity</h2>
      <p id="identity-help">
        {app
          ? 'Enter the 6-digit code from your authenticator app. It changes every 30 seconds.'
          : <>Enter the 6-digit code sent to <strong>{target || 'your registered email'}</strong>.</>}
      </p>
      <OtpField key={method} busy={locked} value={value} status={status}
        onChange={onChange} describedBy="identity-help" />
      {message && (
        <p className="identity-message" role={status === 'error' ? 'alert' : 'status'}>{message}</p>
      )}
      <button type="submit" disabled={locked || value.length !== 6}>
        {busy && !sending ? 'Verifying…' : 'Verify code'}
      </button>
      {(!app || fallbackAvailable) && (
        <button type="button" disabled={locked} className="identity-alternative"
          onClick={async () => {
            setSending(true);
            try { await onResend(); } finally { setSending(false); }
          }}>
          {sending ? 'Sending…' : app ? 'Use an email code instead' : 'Resend email code'}
        </button>
      )}
      <button className="identity-back" type="button" disabled={locked} onClick={onBack}>
        Back to sign in
      </button>
    </form>
  );
}
