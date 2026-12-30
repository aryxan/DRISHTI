import React, { useEffect, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import {
  confirmPasswordReset,
  getTrustedDeviceToken,
  loginWithCredentials,
  mapBackendRoleToFrontend,
  requestPasswordReset,
  resendOtpChallenge,
  saveTrustedDeviceToken,
  verifyOtpChallenge,
} from '../services/securityApi';
import CodeSlots from './reactbits/CodeSlots';
import { DrishtiLoadingOverlay } from './DrishtiLoadingOverlay';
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
  const [generatedOtp, setGeneratedOtp] = useState('');
  const [otpValue, setOtpValue] = useState('');
  const [otpStatus, setOtpStatus] = useState<'idle' | 'error' | 'success'>('idle');
  const [otpMessage, setOtpMessage] = useState<string | null>(null);

  const [resetIdentifier, setResetIdentifier] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [rememberDevice, setRememberDevice] = useState(false);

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
      const trustedToken = getTrustedDeviceToken(username);
      const challenge = await loginWithCredentials(username, password, trustedToken);
      if (challenge.status === 'authenticated' && challenge.access_token && challenge.user) {
        if (challenge.trusted_device_token) {
          saveTrustedDeviceToken(
            [challenge.user.username, challenge.user.email, username],
            challenge.trusted_device_token
          );
        }
        login(
          mapBackendRoleToFrontend(challenge.user.role),
          challenge.user.username,
          challenge.access_token,
          {
            user_id: challenge.user.id,
            display_name: challenge.user.full_name,
            email: challenge.user.email,
            phone_number: challenge.user.phone_number,
            availability_status:
              (challenge.user.availability_status as 'at_work' | 'away' | 'holiday') || 'at_work',
            department: challenge.user.department,
            location: challenge.user.location,
            bio: challenge.user.bio,
            last_signed_in_at: challenge.user.last_signed_in_at,
            session_expires_at: challenge.expires_at || undefined,
          }
        );
        if (onLoginSuccess) {
          await onLoginSuccess();
        }
        onClose();
        return;
      }
      setChallengeId(challenge.challenge_id || '');
      setMaskedTarget(challenge.delivery_target || '');
      setGeneratedOtp(challenge.dev_otp || '');
      setOtpValue('');
      setOtpStatus('idle');
      setOtpMessage(`6-digit OTP sent to ${challenge.delivery_target || ''}`);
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
    if (!challengeId) return;
    setIsSubmitting(true);
    try {
      const challenge = await resendOtpChallenge(challengeId);
      setChallengeId(challenge.challenge_id || '');
      setMaskedTarget(challenge.delivery_target || '');
      setGeneratedOtp(challenge.dev_otp || '');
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
    if (!challengeId) return;
    setIsSubmitting(true);
    try {
      const verified = await verifyOtpChallenge(challengeId, code, rememberDevice);
      if (verified.trusted_device_token) {
        saveTrustedDeviceToken(
          [verified.user.username, verified.user.email, username],
          verified.trusted_device_token
        );
      }
      login(
        mapBackendRoleToFrontend(verified.user.role),
        verified.user.username,
        verified.access_token,
        {
          user_id: verified.user.id,
          display_name: verified.user.full_name,
          email: verified.user.email,
          phone_number: verified.user.phone_number,
          availability_status:
            (verified.user.availability_status as 'at_work' | 'away' | 'holiday') || 'at_work',
          department: verified.user.department,
          location: verified.user.location,
          bio: verified.user.bio,
          last_signed_in_at: verified.user.last_signed_in_at,
          allowed_dashboards: verified.user.allowed_dashboards,
          session_expires_at: verified.expires_at,
        }
      );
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
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/40 backdrop-blur-xs animate-in fade-in">
      <div className="bg-white border border-slate-200 rounded-2xl max-w-md w-full p-6 shadow-2xl relative text-slate-900">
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
              ? 'DRISHTI OPERATOR AUTH'
              : step === 'otp'
              ? 'TWO-FACTOR OTP CHECK'
              : 'RESET ACCOUNT PASSWORD'}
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
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="Enter username or registered email"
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
              <div className="relative">
                <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  autoFocus
                  placeholder="••••••••"
                  className="w-full bg-white border border-slate-300 rounded-lg pl-9 pr-3 py-2 text-xs text-slate-900 focus:outline-none focus:border-slate-800 font-mono shadow-2xs"
                />
              </div>
            </div>

            <label className="flex items-center gap-2 text-xs text-slate-600 cursor-pointer select-none">
              <input
                type="checkbox"
                checked={rememberDevice}
                onChange={(e) => setRememberDevice(e.target.checked)}
                className="w-4 h-4 rounded border-slate-300 text-[#175999] focus:ring-[#175999]"
              />
              <span>Remember this device for 3 days (skip email OTP)</span>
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
                {isSubmitting ? 'Verifying...' : 'Send 6-Digit OTP'}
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

            <CodeSlots
              length={6}
              value={otpValue}
              status={otpStatus}
              autoFocus
              onChange={(code) => {
                setOtpValue(code);
                if (otpStatus === 'error') setOtpStatus('idle');
              }}
              accentColor="#76dcb4"
              inkColor="#f5f5f5"
              slotColor="#171719"
              digitColor="#fafafa"
              dangerColor="#ff8585"
              slotSize={40}
              gap={5}
              radius={10}
            />

            <input
              type="password"
              required
              minLength={6}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="New Password * (min 6 chars)"
              className="w-full bg-white border border-slate-300 rounded-lg px-3 py-2 text-xs font-mono text-slate-900"
            />
            <input
              type="password"
              required
              minLength={6}
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              placeholder="Confirm New Password *"
              className="w-full bg-white border border-slate-300 rounded-lg px-3 py-2 text-xs font-mono text-slate-900"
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
                  OTP sent to {maskedTarget || username}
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

            <div className="py-2 flex flex-col items-center gap-2">
              <span className="text-[11px] font-mono text-slate-500 uppercase">
                Enter 6-Digit Verification Code
              </span>
              <CodeSlots
                length={6}
                value={otpValue}
                status={otpStatus}
                autoFocus
                onChange={(code) => {
                  setOtpValue(code);
                  if (otpStatus === 'error') setOtpStatus('idle');
                }}
                onComplete={handleOtpComplete}
                accentColor="#76dcb4"
                inkColor="#f5f5f5"
                slotColor="#171719"
                digitColor="#fafafa"
                dangerColor="#ff8585"
                slotSize={42}
                gap={5}
                radius={10}
                bounce={0.2}
                settle={0.3}
                rise={8}
                cascade={20}
              />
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
      </div>
      <DrishtiLoadingOverlay visible={isSubmitting} label="Verifying Credentials..." />
    </div>
  );
};
