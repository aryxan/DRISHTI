import React, { useEffect, useState } from 'react';
import { CheckCircle2, LogOut, RefreshCw, ShieldCheck, Smartphone } from 'lucide-react';
import { confirmTotp, setupTotp, type TotpSetupResponse } from '../services/securityApi';
import type { UserSession } from '../types/auth';

interface AuthenticatorEnrollmentGateProps {
  user: UserSession;
  onEnrolled: () => void;
  onLogout: () => void;
}

export const AuthenticatorEnrollmentGate: React.FC<AuthenticatorEnrollmentGateProps> = ({
  user,
  onEnrolled,
  onLogout,
}) => {
  const [setupData, setSetupData] = useState<TotpSetupResponse | null>(null);
  const [code, setCode] = useState('');
  const [loading, setLoading] = useState(true);
  const [verifying, setVerifying] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadSetup = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await setupTotp();
      setSetupData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to initialize authenticator setup.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadSetup();
  }, []);

  const handleConfirm = async (e: React.FormEvent) => {
    e.preventDefault();
    if (code.length !== 6 || verifying) return;
    setVerifying(true);
    setError(null);
    try {
      await confirmTotp(code);
      onEnrolled();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Invalid 6-digit authenticator code.');
    } finally {
      setVerifying(false);
    }
  };

  return (
    <div className="dr-enroll min-h-screen bg-[#F5F7FA] text-[#0F172A] flex items-center justify-center p-4 sm:p-8">
      <div className="w-full max-w-xl bg-white border border-[#D9E2EC] rounded-2xl shadow-lg p-6 sm:p-8 space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4 border-b border-[#E2E8F0] pb-5">
          <div className="space-y-1.5">
            <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-[#EFF6FF] border border-[#BFDBFE] text-[#1D4ED8] text-[11px] font-mono font-bold uppercase tracking-wider">
              <ShieldCheck className="w-3.5 h-3.5" />
              Required Security Setup
            </div>
            <h1 className="text-2xl font-heading font-bold text-[#0F172A]">
              Set Up Authenticator App
            </h1>
            <p className="text-sm text-[#475569]">
              Welcome, <span className="font-semibold text-[#0F172A]">{user.display_name}</span>.
              Before entering your DRISHTI portal, link <strong>Google Authenticator</strong> or{' '}
              <strong>Microsoft Authenticator</strong> to your account.
            </p>
          </div>
          <button
            type="button"
            onClick={onLogout}
            className="self-start inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-[#D9E2EC] bg-white hover:bg-[#F8FAFC] text-xs font-medium text-[#334155] cursor-pointer shrink-0"
          >
            <LogOut className="w-3.5 h-3.5" />
            Sign Out
          </button>
        </div>

        {loading ? (
          <div className="py-10 text-center text-sm text-[#475569]">
            Generating your authenticator QR code...
          </div>
        ) : setupData ? (
          <form onSubmit={handleConfirm} className="space-y-5">
            <div className="flex flex-col sm:flex-row items-center gap-5 bg-[#F8FAFC] border border-[#E2E8F0] rounded-xl p-4">
              <img
                src={setupData.qr_data_url}
                alt="Authenticator QR Code"
                className="w-40 h-40 rounded-lg border border-[#CBD5E1] bg-white p-2 shrink-0"
              />
              <div className="space-y-2.5 text-xs text-[#334155] w-full">
                <div className="flex items-center gap-2 font-semibold text-[#0F172A] text-sm">
                  <Smartphone className="w-4 h-4 text-[#1D4ED8]" />
                  Scan with Google or Microsoft Authenticator
                </div>
                <ol className="list-decimal list-inside space-y-1 text-[#475569]">
                  <li>Open Google Authenticator or Microsoft Authenticator on your phone.</li>
                  <li>Tap <strong>+</strong> and choose <strong>Scan a QR code</strong>.</li>
                  <li>Enter the 6-digit code shown in the app below.</li>
                </ol>
                <div className="font-mono text-[11px] bg-white border border-[#CBD5E1] rounded-md px-2.5 py-1.5 break-all select-all text-[#0F172A]">
                  Manual key: {setupData.secret}
                </div>
              </div>
            </div>

            <div className="space-y-2">
              <label className="block text-xs font-mono font-semibold text-[#334155] uppercase">
                Enter 6-Digit Authenticator Code
              </label>
              <div className="flex flex-col sm:flex-row gap-2.5">
                <input
                  type="text"
                  inputMode="numeric"
                  maxLength={6}
                  required
                  autoFocus
                  value={code}
                  onChange={(e) => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                  placeholder="000000"
                  className="flex-1 h-11 px-4 rounded-xl border border-[#CBD5E1] bg-white text-center font-mono text-lg tracking-[0.35em] text-[#0F172A] focus:outline-none focus:border-[#1D4ED8]"
                />
                <button
                  type="submit"
                  disabled={verifying || code.length !== 6}
                  className="h-11 px-5 rounded-xl bg-[#1D4ED8] hover:bg-[#1E40AF] disabled:opacity-50 text-white text-xs font-mono font-bold uppercase tracking-wider inline-flex items-center justify-center gap-2 cursor-pointer"
                >
                  <CheckCircle2 className="w-4 h-4" />
                  {verifying ? 'Verifying...' : 'Verify & Continue'}
                </button>
              </div>
            </div>

            {error && (
              <div className="p-3 rounded-lg bg-red-50 border border-red-200 text-xs font-mono text-red-700">
                {error}
              </div>
            )}

            <div className="flex items-center justify-between pt-2 border-t border-[#E2E8F0] text-xs text-[#64748B]">
              <span>Email OTP remains available if your phone is unavailable later.</span>
              <button
                type="button"
                onClick={loadSetup}
                className="inline-flex items-center gap-1 text-[#1D4ED8] hover:underline cursor-pointer shrink-0"
              >
                <RefreshCw className="w-3 h-3" />
                Regenerate QR
              </button>
            </div>
          </form>
        ) : (
          <div className="space-y-3 text-center py-6">
            <p className="text-sm text-red-600">{error || 'Unable to load QR code.'}</p>
            <button
              type="button"
              onClick={loadSetup}
              className="px-4 py-2 rounded-lg bg-[#1D4ED8] text-white text-xs font-medium cursor-pointer"
            >
              Retry
            </button>
          </div>
        )}
      </div>
    </div>
  );
};
