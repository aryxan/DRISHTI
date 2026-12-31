import { PasswordField } from './PasswordField';
import React, { useEffect, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import {
  confirmPasswordReset,
  getTrustedDeviceToken,
  loginWithCredentials,
  requestPasswordReset,
  resendOtpChallenge,
  verifyOtpChallenge,
} from '../services/securityApi';
import { OtpField } from './OtpField';
import { ArrowRight, Lock, MailCheck, RefreshCw, User, X } from 'lucide-react';

interface LoginModalProps {
  isOpen: boolean;
  onClose: () => void;
  onLoginSuccess?: () => void | Promise<void>;
}

export const LoginModal: React.FC<LoginModalProps> = ({ isOpen, onClose, onLoginSuccess }) => {
  const { user, login } = useAuth();

  const [username, setUsername] = useState(user?.username || '');
  const [password, setPassword] = useState('');
  const [credError, setCredError] = useState<string | null>(null);
  const [successNotice, setSuccessNotice] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const [step, setStep] = useState<'credentials' | 'otp' | 'forgot' | 'forgot-verify'>('credentials');
  const [challengeId, setChallengeId] = useState('');
  const [maskedTarget, setMaskedTarget] = useState('');
  const [authMethod, setAuthMethod] = useState<'email_otp' | 'totp'>('email_otp');
  const [fallbackAvailable, setFallbackAvailable] = useState(false);
  const [generatedOtp, setGeneratedOtp] = useState('');
  const [otpValue, setOtpValue] = useState('');
  const [otpStatus, setOtpStatus] = useState<'idle' | 'error' | 'success'>('idle');
  const [otpMessage, setOtpMessage] = useState<string | null>(null);

  const [resetIdentifier, setResetIdentifier] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [rememberDevice, setRememberDevice] = useState(true);

  useEffect(() => {
    if (isOpen) {
      setUsername(user?.username || '');
      setPassword('');
      setCredError(null);
      setSuccessNotice(null);
      setStep('credentials');
      setChallengeId('');
      setMaskedTarget('');
      setGeneratedOtp('');
      setOtpValue('');
      setOtpStatus('idle');
      setOtpMessage(null);
      setResetIdentifier(user?.username || '');
      setNewPassword('');
      setConfirmPassword('');
    }
  }, [isOpen, user]);

  if (!isOpen) return null;

  const handleCredentialsSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setCredError(null);
    setSuccessNotice(null);
    setIsSubmitting(true);
    try {
      const trustedToken = rememberDevice ? getTrustedDeviceToken(username) : null;
      const challenge = await loginWithCredentials(username, password, trustedToken);
      if (challenge.status === 'authenticated' && challenge.access_token && challenge.user) {
        login(challenge);
        if (onLoginSuccess) {
          await onLoginSuccess();
        }
        onClose();
        return;
      }
      setChallengeId(challenge.challenge_id || '');
      setMaskedTarget(challenge.delivery_target || '');
      setGeneratedOtp(challenge.dev_otp || '');
      setAuthMethod(challenge.auth_method || 'email_otp');
      setFallbackAvailable(Boolean(challenge.fallback_available));
      setOtpValue('');
      setOtpStatus('idle');
      setOtpMessage(null);
      setStep('otp');
    } catch (err) {
      setCredError(err instanceof Error ? err.message : 'Authentication failed.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleForgotSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setCredError(null);
    setIsSubmitting(true);
    try {
      const challenge = await requestPasswordReset(resetIdentifier);
      setChallengeId(challenge.challenge_id || '');
      setMaskedTarget(challenge.delivery_target || '');
      setGeneratedOtp(challenge.dev_otp || '');
      setAuthMethod(challenge.auth_method || 'email_otp');
      setFallbackAvailable(Boolean(challenge.fallback_available));
      setOtpValue('');
      setOtpStatus('idle');
      setOtpMessage(`Password reset OTP sent to ${challenge.delivery_target}`);
      setStep('forgot-verify');
    } catch (err) {
      setCredError(err instanceof Error ? err.message : 'Failed to request password reset.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleResetPasswordSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (otpValue.length !== 6) {
      setOtpStatus('error');
      setOtpMessage('Enter the 6-digit password reset OTP.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setOtpStatus('error');
      setOtpMessage('Passwords do not match.');
      return;
    }
    setIsSubmitting(true);
    try {
      const res = await confirmPasswordReset(challengeId, otpValue, newPassword);
      setOtpStatus('success');
      setSuccessNotice(res.message);
      setPassword('');
      setNewPassword('');
      setConfirmPassword('');
      setStep('credentials');
    } catch (err) {
      setOtpStatus('error');
      setOtpMessage(err instanceof Error ? err.message : 'Failed to reset password.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleResendOtp = async () => {
    if (!challengeId || isSubmitting) return;
    setIsSubmitting(true);
    try {
      const challenge = await resendOtpChallenge(challengeId);
      setChallengeId(challenge.challenge_id || '');
      setMaskedTarget(challenge.delivery_target || '');
      setGeneratedOtp(challenge.dev_otp || '');
      setAuthMethod(challenge.auth_method || 'email_otp');
      setFallbackAvailable(Boolean(challenge.fallback_available));
      setOtpValue('');
      setOtpStatus('idle');
      setOtpMessage(`New 6-digit OTP sent to ${challenge.delivery_target}`);
    } catch (err) {
      setOtpStatus('error');
      setOtpMessage(err instanceof Error ? err.message : 'Failed to resend OTP.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleOtpComplete = async (code: string) => {
    if (!challengeId || isSubmitting) return;
    setIsSubmitting(true);
    try {
      const verified = await verifyOtpChallenge(challengeId, code, rememberDevice);
      login(verified);
      setOtpStatus('success');
      setOtpMessage('OTP verified. Syncing session...');
      if (onLoginSuccess) {
        await onLoginSuccess();
      }
      window.setTimeout(() => {
        onClose();
      }, 450);
    } catch (err) {
      setOtpStatus('error');
      setOtpMessage(
        err instanceof Error ? err.message : 'Invalid OTP. Check the 6-digit code and try again.'
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/70">
      <div className="access-panel relative bg-white text-slate-900" role="dialog" aria-label="Secure access">
        <button
          type="button"
          onClick={onClose}
          className="absolute top-4 right-4 p-1 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 cursor-pointer"
        >
          <X className="w-4 h-4" />
        </button>

        <div className="text-center mb-6">
          <div className="w-12 h-12 rounded-xl bg-[#1D4ED8]/10 border border-[#1D4ED8]/20 flex items-center justify-center mx-auto mb-3 shadow-2xs">
            <Lock className="w-6 h-6 text-[#1D4ED8]" />
          </div>
          <h2 className="text-lg font-bold text-slate-900 font-heading tracking-wider">
            {step === 'credentials'
              ? 'Sign in to DRISHTI'
              : step === 'otp'
              ? 'Verify your email'
              : 'Reset your password'}
          </h2>
          <p className="text-xs text-slate-500 mt-1">
            {step === 'credentials'
              ? 'Sign in with registered username or email & password'
              : step === 'otp'
              ? 'Enter the 6-digit verification code sent to your registered email'
              : 'Verify your identity via registered email OTP to set a new password'}
          </p>
        </div>

        {step === 'credentials' ? (
          <form onSubmit={handleCredentialsSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-mono text-slate-700 mb-1.5 font-medium">
                Username or Email
              </label>
              <div className="relative">
                <User className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  autoFocus aria-label="Username or email" autoComplete="username" value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="Username or email"
                  required
                  className="w-full bg-white border border-slate-300 rounded-lg pl-9 pr-3 py-2 text-xs text-slate-900 focus:outline-none focus:border-slate-800 font-mono shadow-2xs"
                />
              </div>
            </div>

            <div>
              <div className="flex items-center justify-between mb-1.5">
                <label className="block text-xs font-mono text-slate-700 font-medium">
                  Password
                </label>
                <button
                  type="button"
                  onClick={() => {
                    setCredError(null);
                    setSuccessNotice(null);
                    setResetIdentifier(username);
                    setStep('forgot');
                  }}
                  className="text-[11px] font-mono text-[#1D4ED8] hover:underline cursor-pointer"
                >
                  Forgot Password?
                </button>
              </div>
              <PasswordField value={password} onChange={setPassword} />
            </div>

            <label className="flex items-center gap-2 text-xs text-slate-600 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={rememberDevice}
                onChange={(e) => setRememberDevice(e.target.checked)}
                className="w-4 h-4 rounded border-slate-300 text-[#175999] focus:ring-[#175999]"
              />
              <span>Stay signed in for 3 days. Uncheck on shared devices.</span>
            </label>

            {successNotice && (
              <div className="p-2.5 rounded-lg bg-emerald-50 border border-emerald-200 text-xs font-mono text-emerald-800">
                {successNotice}
              </div>
            )}

            {credError && (
              <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-xs font-mono text-red-700">
                {credError}
              </div>
            )}

            <div className="pt-2">
              <button
                type="submit"
                disabled={isSubmitting}
                className="w-full py-2.5 rounded-lg bg-[#C2410C] hover:bg-[#9A3412] disabled:opacity-60 text-white font-mono text-xs font-bold tracking-wider uppercase shadow-xs transition-all flex items-center justify-center gap-2 cursor-pointer"
              >
                {isSubmitting ? 'Verifying...' : 'Continue'}
                <ArrowRight className="w-4 h-4" />
              </button>
            </div>
          </form>
        ) : step === 'forgot' ? (
          <form onSubmit={handleForgotSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-mono text-slate-700 mb-1.5 font-medium">
                Registered Email or Username
              </label>
              <div className="relative">
                <User className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={resetIdentifier}
                  onChange={(e) => setResetIdentifier(e.target.value)}
                  placeholder="Enter your registered email or username"
                  required
                  autoFocus
                  className="w-full bg-white border border-slate-300 rounded-lg pl-9 pr-3 py-2 text-xs text-slate-900 focus:outline-none focus:border-slate-800 font-mono shadow-2xs"
                />
              </div>
            </div>

            {credError && (
              <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-xs font-mono text-red-700">
                {credError}
              </div>
            )}

            <button
              type="submit"
              disabled={isSubmitting}
              className="w-full py-2.5 rounded-lg bg-[#1D4ED8] hover:bg-[#1E40AF] disabled:opacity-60 text-white font-mono text-xs font-bold tracking-wider uppercase shadow-xs transition-all flex items-center justify-center gap-2 cursor-pointer"
            >
              {isSubmitting ? 'Sending...' : 'Send Password Reset OTP'}
              <ArrowRight className="w-4 h-4" />
            </button>

            <div className="pt-2 border-t border-slate-100 text-xs font-mono">
              <button
                type="button"
                onClick={() => {
                  setCredError(null);
                  setStep('credentials');
                }}
                className="text-slate-500 hover:text-[#0F172A] cursor-pointer"
              >
                ← Back to Sign In
              </button>
            </div>
          </form>
        ) : step === 'forgot-verify' ? (
          <form onSubmit={handleResetPasswordSubmit} className="flex flex-col items-center gap-3">
            <div className="w-full p-3 rounded-xl bg-amber-50 border border-amber-200 flex items-start gap-2.5 text-xs">
              <MailCheck className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" />
              <div className="flex-1 min-w-0">
                <div className="font-semibold text-amber-900">
                  Reset OTP sent to {maskedTarget}
                </div>
                {generatedOtp && (
                  <div className="font-mono text-[11px] text-amber-800 mt-0.5">
                    Code:{' '}
                    <strong className="px-1.5 py-0.5 rounded bg-white border border-amber-300 select-all">
                      {generatedOtp}
                    </strong>
                  </div>
                )}
              </div>
            </div>

            <OtpField busy={isSubmitting} value={otpValue} status={otpStatus}
              onChange={(code) => {
                setOtpValue(code);
                if (otpStatus === 'error') { setOtpStatus('idle'); setOtpMessage(null); }
              }}
            />

            <PasswordField
              value={newPassword}
              onChange={setNewPassword}
              minLength={6}
              autoComplete="new-password"
              ariaLabel="New Password"
              placeholder="New Password * (min 6 chars)"
              showLeadingIcon={false}
              inputClassName="w-full bg-white border border-slate-300 rounded-lg pl-3 pr-11 py-2 text-xs font-mono text-slate-900"
            />
            <PasswordField
              value={confirmPassword}
              onChange={setConfirmPassword}
              minLength={6}
              autoComplete="new-password"
              ariaLabel="Confirm New Password"
              placeholder="Confirm New Password *"
              showLeadingIcon={false}
              inputClassName="w-full bg-white border border-slate-300 rounded-lg pl-3 pr-11 py-2 text-xs font-mono text-slate-900"
            />

            {otpMessage && (
              <p
                className={`text-xs font-mono text-center ${
                  otpStatus === 'error'
                    ? 'text-red-600'
                    : otpStatus === 'success'
                    ? 'text-emerald-600 font-bold'
                    : 'text-slate-600'
                }`}
              >
                {otpMessage}
              </p>
            )}

            <button
              type="submit"
              disabled={isSubmitting}
              className="w-full py-2.5 rounded-lg bg-[#C2410C] hover:bg-[#9A3412] disabled:opacity-60 text-white font-mono text-xs font-bold tracking-wider uppercase cursor-pointer"
            >
              {isSubmitting ? 'Updating...' : 'Reset Password'}
            </button>

            <div className="w-full flex items-center justify-between pt-2 border-t border-slate-100 text-xs font-mono">
              <button
                type="button"
                onClick={() => setStep('forgot')}
                className="text-slate-500 hover:text-[#0F172A] cursor-pointer"
              >
                ← Back
              </button>
              <button
                type="button"
                disabled={isSubmitting}
                onClick={handleResendOtp}
                className="inline-flex items-center gap-1 text-[#1D4ED8] hover:underline cursor-pointer"
              >
                <RefreshCw className="w-3 h-3" />
                Resend OTP
              </button>
            </div>
          </form>
        ) : (
          <div className="flex flex-col items-center gap-4">
            <div className="w-full p-3 rounded-xl bg-emerald-50 border border-emerald-200 flex items-start gap-2.5 text-xs">
              <MailCheck className="w-4 h-4 text-emerald-700 shrink-0 mt-0.5" />
              <div className="flex-1 min-w-0">
                <div className="font-semibold text-emerald-900">
                  {authMethod === 'totp'
                    ? 'Enter code from Google or Microsoft Authenticator'
                    : `OTP sent to ${maskedTarget || username}`}
                </div>
                {generatedOtp && (
                  <div className="font-mono text-[11px] text-emerald-800 mt-0.5">
                    Dispatched Code:{' '}
                    <strong className="px-1.5 py-0.5 rounded bg-white border border-emerald-300 select-all">
                      {generatedOtp}
                    </strong>
                  </div>
                )}
              </div>
            </div>

            <div className="w-full py-2 flex flex-col items-center gap-2">
              <span className="text-[11px] font-mono text-slate-500 uppercase">
                {authMethod === 'totp'
                  ? 'Enter 6-Digit Authenticator Code'
                  : 'Enter 6-Digit Verification Code'}
              </span>
              <OtpField busy={isSubmitting} value={otpValue} status={otpStatus}
                onChange={(code) => {
                  setOtpValue(code);
                  if (otpStatus === 'error') { setOtpStatus('idle'); setOtpMessage(null); }
                }}
                onComplete={handleOtpComplete}
              />
              {authMethod === 'totp' && fallbackAvailable && (
                <button
                  type="button"
                  disabled={isSubmitting}
                  onClick={handleResendOtp}
                  className="mt-1 text-[11px] font-mono text-[#1D4ED8] hover:underline cursor-pointer"
                >
                  Phone unavailable? Send Email OTP instead
                </button>
              )}
            </div>

            {otpMessage && (
              <p
                className={`text-xs font-mono text-center ${
                  otpStatus === 'error'
                    ? 'text-red-600'
                    : otpStatus === 'success'
                    ? 'text-emerald-600 font-bold'
                    : 'text-slate-600'
                }`}
              >
                {otpMessage}
              </p>
            )}

            <div className="w-full flex items-center justify-between pt-2 border-t border-slate-100 text-xs font-mono">
              <button
                type="button"
                onClick={() => {
                  setStep('credentials');
                  setOtpStatus('idle');
                  setOtpMessage(null);
                }}
                className="text-slate-500 hover:text-[#0F172A] cursor-pointer"
              >
                ← Back
              </button>
              <button
                type="button"
                disabled={isSubmitting}
                onClick={handleResendOtp}
                className="inline-flex items-center gap-1 text-[#1D4ED8] hover:underline disabled:opacity-50 cursor-pointer"
              >
                <RefreshCw className="w-3 h-3" />
                Resend OTP
              </button>
            </div>
          </div>
        )}
        {isSubmitting && <div role="status" className="access-progress">Verifying…</div>}
      </div>
    </div>
  );
};
