import { House, Users, Info, LogIn } from 'lucide-react';
import { Landmark, Clock3 } from 'lucide-react';
import { PasswordField } from './PasswordField';
import { ThemeToggle } from './ThemeToggle';
import React, { useEffect, useState } from 'react';
import { TeamOverview } from './TeamOverview';
import { PlatformHero } from './PlatformHero';
import { IdentityChallenge } from './IdentityChallenge';
import { OtpField } from './OtpField';
import { PortalFooter } from './PortalLayout';
import { useAuth } from '../context/AuthContext';
import {
  bootstrapFirstAdmin,
  confirmPasswordReset,
  fetchBootstrapStatus,
  getTrustedDeviceToken,
  loginWithCredentials,
  requestPasswordReset,
  resendOtpChallenge,
  signupUser,
  verifyOtpChallenge,
  verifySignupOtp,
} from '../services/securityApi';
import {
  ArrowRight,
  MailCheck,
  Menu,
  RefreshCw,
  User,
  X,
} from 'lucide-react';
import './landing-effects.css';

type FontScale = 'sm' | 'md' | 'lg';
const FONT_SCALE_KEY = 'drishti_font_scale';
const FONT_SCALE_PX: Record<FontScale, string> = {
  sm: '14px',
  md: '16px',
  lg: '18px',
};

const LandingClock: React.FC = () => {
  const [now, setNow] = useState(() => new Date());

  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    const elements = Array.from(document.querySelectorAll<HTMLElement>('[data-scroll-reveal]'));
    if (!elements.length || window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      elements.forEach((element) => element.classList.add('is-visible'));
      return;
    }

    const observer = new IntersectionObserver(
      (entries) => entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-visible');
          observer.unobserve(entry.target);
        }
      }),
      { threshold: 0.12, rootMargin: '0px 0px -8% 0px' },
    );
    elements.forEach((element) => observer.observe(element));
    return () => observer.disconnect();
  }, []);

  const timeStr = now.toLocaleTimeString('en-IN', {
    hour12: false,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    timeZone: 'Asia/Kolkata',
  });
  const dateStr = now.toLocaleDateString('en-GB', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    timeZone: 'Asia/Kolkata',
  });

  return (
    <div
      className="dr-time hidden sm:grid"
      aria-label="Current India Standard Time and date"
    >
      <Clock3 size={20} strokeWidth={1.6} aria-hidden /><strong>{timeStr} IST</strong>
      <span className="text-[11px] text-[#465E73]">{dateStr}</span>
    </div>
  );
};

export const LandingPage: React.FC = () => {
  const [isLoginOpen, setIsLoginOpen] = useState(false);
  const [activeSection, setActiveSection] = useState<'home' | 'about' | 'team'>('home');
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [fontScale, setFontScale] = useState<FontScale>(() => {
    if (typeof window === 'undefined') return 'md';
    const saved = window.localStorage.getItem(FONT_SCALE_KEY) as FontScale | null;
    return saved === 'sm' || saved === 'lg' ? saved : 'md';
  });

  useEffect(() => {
    if (typeof document === 'undefined') return;
    document.documentElement.style.fontSize = FONT_SCALE_PX[fontScale];
    window.localStorage.setItem(FONT_SCALE_KEY, fontScale);
    return () => {
      document.documentElement.style.fontSize = '';
    };
  }, [fontScale]);

  useEffect(() => {
    const onScroll = () => {
      const teamEl = document.getElementById('team');
      const aboutEl = document.getElementById('about');
      const probeY = window.scrollY + 220;
      if (teamEl && probeY >= teamEl.offsetTop) {
        setActiveSection('team');
      } else if (aboutEl && probeY >= aboutEl.offsetTop) {
        setActiveSection('about');
      } else {
        setActiveSection('home');
      }
    };

    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  useEffect(() => {
    if (location.hash === '#portal-footer') {
      const frame = requestAnimationFrame(() => document.getElementById('portal-footer')?.scrollIntoView());
      return () => cancelAnimationFrame(frame);
    }
  }, []);
  const handleOpenLogin = () => setIsLoginOpen(true);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 font-sans scroll-smooth overflow-x-clip">
      {/* Level 1 — Utility Bar & Level 2 — Brand Header (matches Command Center PortalHeader) */}
      <div className="dr-mast w-full">
        {/* Level 1 — Utility Bar */}
        <div className="dr-utility">
          <div className="max-w-[1600px] mx-auto px-4 sm:px-6 lg:px-8 min-h-[34px] py-1 flex flex-wrap items-center justify-between gap-2 text-[12px]">
            <div className="flex items-center gap-2.5 min-w-0">
              <span className="dr-team">
                <Landmark size={15} aria-hidden />Team Netravyuh
              </span>
              <span className="w-px h-3.5 bg-[#B7C7D8] hidden sm:inline-block" aria-hidden="true" />
              <span className="hidden sm:inline text-[#334E68] truncate">
                Thapar Institute of Engineering &amp; Technology, Patiala
              </span>
            </div>

            <div className="flex items-center gap-2 sm:gap-3 shrink-0">
              <ThemeToggle />
              <a
                href="#home"
                className="max-sm:sr-only focus:not-sr-only text-[#10365B] hover:underline font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-[#175999] rounded px-1"
              >
                Skip to main content
              </a>
              <span className="w-px h-3.5 bg-[#B7C7D8]" aria-hidden="true" />
              <div
                className="inline-flex items-center gap-1"
                role="group"
                aria-label="Text size controls"
              >
                <button
                  type="button"
                  onClick={() => setFontScale('sm')}
                  aria-label="Decrease text size"
                  aria-pressed={fontScale === 'sm'}
                  className={`px-1.5 py-0.5 rounded text-[11px] font-semibold cursor-pointer transition-colors ${
                    fontScale === 'sm'
                      ? 'bg-[#10365B] text-white'
                      : 'text-[#10365B] hover:bg-[#D9E2EC]'
                  }`}
                >
                  A−
                </button>
                <button
                  type="button"
                  onClick={() => setFontScale('md')}
                  aria-label="Reset text size"
                  aria-pressed={fontScale === 'md'}
                  className={`px-1.5 py-0.5 rounded text-[11px] font-semibold cursor-pointer transition-colors ${
                    fontScale === 'md'
                      ? 'bg-[#10365B] text-white'
                      : 'text-[#10365B] hover:bg-[#D9E2EC]'
                  }`}
                >
                  A
                </button>
                <button
                  type="button"
                  onClick={() => setFontScale('lg')}
                  aria-label="Increase text size"
                  aria-pressed={fontScale === 'lg'}
                  className={`px-1.5 py-0.5 rounded text-[11px] font-semibold cursor-pointer transition-colors ${
                    fontScale === 'lg'
                      ? 'bg-[#10365B] text-white'
                      : 'text-[#10365B] hover:bg-[#D9E2EC]'
                  }`}
                >
                  A+
                </button>
              </div>
            </div>
          </div>
        </div>

        {/* Level 2 — Primary Brand Header */}
        <header className="dr-brand">
          <div className="max-w-[1600px] mx-auto px-4 sm:px-6 lg:px-8 min-h-[76px] py-3 flex flex-wrap items-center justify-between gap-4">
            {/* Left: Logo + Brand Name + Subtitle */}
            <a href="#home" className="flex items-center gap-3.5 min-w-0 shrink-0">
              <img
                src="/logo.svg"
                alt="DRISHTI"
                width={48}
                height={48}
                className="w-11 h-11 sm:w-12 sm:h-12 rounded-[8px] border border-[#D9E2EC] shrink-0"
              />
              <div className="min-w-0">
                <div className="text-[22px] sm:text-[26px] font-bold tracking-tight text-[#10365B] leading-none">
                  DRISHTI
                </div>
                <div className="text-[14px] sm:text-[15px] font-medium text-[#465E73] mt-1 leading-tight">
                  C4I Surveillance Platform
                </div>
              </div>
              <span className="dr-viksit"><small>We support</small><img src="/viksit-abhiyan.png" alt="Viksit Bharat Abhiyan 1947 to 2047" /></span>
            </a>

            {/* Right: Clock + Operator Login */}
            <div className="flex items-center gap-2.5 sm:gap-3.5 flex-wrap">
              <LandingClock />
              <span className="hidden sm:inline-block w-px h-6 bg-[#D9E2EC]" aria-hidden="true" />
              <button
                type="button"
                onClick={handleOpenLogin}
                className="dr-login"
              >
                <LogIn size={17} aria-hidden /> Operator Login
              </button>
            </div>
          </div>
        </header>
      </div>

      {/* Level 3 — Sticky Solid Navy Primary Navigation Bar */}
      <nav
        aria-label="Primary navigation"
        className="dr-nav sticky top-0 z-30 text-white"
      >
        <div className="max-w-[1600px] mx-auto px-4 sm:px-6 lg:px-8">
          {/* Mobile toggle row */}
          <div className="flex lg:hidden items-center justify-between h-12">
            <span className="text-[14px] font-medium text-white">
              {activeSection === 'about'
                ? 'About Netravyuh'
                : activeSection === 'team'
                  ? 'Meet Our Team'
                  : 'Home'}
            </span>
            <button
              type="button"
              onClick={() => setMobileNavOpen((v) => !v)}
              aria-expanded={mobileNavOpen}
              aria-label={mobileNavOpen ? 'Close navigation menu' : 'Open navigation menu'}
              className="p-2 rounded-[6px] text-white hover:bg-[#164C7E] cursor-pointer"
            >
              {mobileNavOpen ? <X className="w-5 h-5" /> : <Menu className="w-5 h-5" />}
            </button>
          </div>

          {/* Desktop horizontal nav */}
          <div className="hidden lg:flex items-center overflow-x-auto no-scrollbar">
            {[
              { id: 'home' as const, label: 'Home' },
              { id: 'about' as const, label: 'About Netravyuh' },
              { id: 'team' as const, label: 'Meet Our Team' },
            ].map((item) => {
              const isActive = activeSection === item.id;
              return (
                <a
                  key={item.id}
                  href={`#${item.id}`}
                  onClick={() => setActiveSection(item.id)}
                  aria-current={isActive ? 'page' : undefined}
                  className={`relative h-[50px] px-4 inline-flex items-center gap-2 text-[15px] font-medium whitespace-nowrap transition-colors duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#FFAB52] ${
                    isActive
                      ? 'bg-[#175999] text-white border-b-[3px] border-[#FFAB52]'
                      : 'text-[#E8EEF5] hover:bg-[#164C7E] hover:text-white border-b-[3px] border-transparent'
                  }`}
                >
                  <span className="inline-flex gap-2 items-center">
                    {item.id==='home' ? <House size={16}/> : item.id==='about' ? <Info size={16}/> : <Users size={16}/>}
                    {item.label}
                  </span>
                </a>
              );
            })}
          </div>

          {/* Mobile collapsible nav */}
          {mobileNavOpen && (
            <div className="lg:hidden pb-3 pt-1 border-t border-white/15 flex flex-col gap-1">
              {[
                { id: 'home' as const, label: 'Home' },
                { id: 'about' as const, label: 'About Netravyuh' },
                { id: 'team' as const, label: 'Meet Our Team' },
              ].map((item) => {
                const isActive = activeSection === item.id;
                return (
                  <a
                    key={item.id}
                    href={`#${item.id}`}
                    onClick={() => {
                      setActiveSection(item.id);
                      setMobileNavOpen(false);
                    }}
                    aria-current={isActive ? 'page' : undefined}
                    className={`w-full px-3 py-2.5 rounded-[6px] flex items-center text-[14px] font-medium ${
                      isActive
                        ? 'bg-[#175999] text-white border-l-[3px] border-[#FFAB52]'
                        : 'text-[#E8EEF5] hover:bg-[#164C7E]'
                    }`}
                  >
                    {item.label}
                  </a>
                );
              })}
            </div>
          )}
        </div>
      </nav>

      <div className="landing-hero-frame" data-scroll-reveal="hero">
        <PlatformHero suspended={isLoginOpen} />
      </div>

      <TeamOverview onLogin={handleOpenLogin} />

      <PortalFooter
        navLinks={[
          { label: 'Home', href: '#home' },
          { label: 'About Netravyuh', href: '#about' },
          { label: 'Meet Our Team', href: '#team' },
          { label: 'Operator Login', onClick: handleOpenLogin },
        ]}
      />

      {isLoginOpen && <AccessDialog onClose={() => setIsLoginOpen(false)} />}
    </div>
  );
};

function AccessDialog({ onClose }: { onClose: () => void }) {
  const { login } = useAuth();
  const dialog = React.useRef<HTMLDialogElement>(null);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [credError, setCredError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [needsBootstrap, setNeedsBootstrap] = useState(false);
  const [bootstrapName, setBootstrapName] = useState('');
  const [bootstrapEmail, setBootstrapEmail] = useState('');
  const [bootstrapPhone, setBootstrapPhone] = useState('');

  const [step, setStep] = useState<
    'credentials' | 'otp' | 'signup' | 'signup-otp' | 'forgot' | 'forgot-verify'
  >('credentials');
  const [resetIdentifier, setResetIdentifier] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [signupRole, setSignupRole] = useState<'operator' | 'analyst'>('operator');
  const [signupSuccess, setSignupSuccess] = useState<string | null>(null);
  const [challengeId, setChallengeId] = useState<string>('');
  const [maskedTarget, setMaskedTarget] = useState<string>('');
  const [authMethod, setAuthMethod] = useState<'email_otp' | 'totp'>('email_otp');
  const [fallbackAvailable, setFallbackAvailable] = useState<boolean>(false);
  const [generatedOtp, setGeneratedOtp] = useState<string>('');
  const [otpValue, setOtpValue] = useState<string>('');
  const [otpStatus, setOtpStatus] = useState<'idle' | 'error' | 'success'>('idle');
  const [otpMessage, setOtpMessage] = useState<string | null>(null);
  const [rememberDevice, setRememberDevice] = useState(true);

  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    node.querySelector<HTMLInputElement>('input[autocomplete=username]')?.focus();
    let cancelled = false;
    void fetchBootstrapStatus().then(status => {
      if (!cancelled) setNeedsBootstrap(status.needs_bootstrap);
    }).catch(() => {});
    return () => { cancelled = true; node.close(); };
  }, []);

  const handleBootstrapSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setCredError(null);
    setIsSubmitting(true);
    try {
      await bootstrapFirstAdmin({
        username,
        full_name: bootstrapName,
        email: bootstrapEmail,
        phone_number: bootstrapPhone,
        password,
      });
      setNeedsBootstrap(false);
      const challenge = await loginWithCredentials(username, password);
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
      setCredError(err instanceof Error ? err.message : 'Failed to initialize Security Auditor.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleForgotSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setCredError(null);
    setSignupSuccess(null);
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
      setOtpMessage(`Password reset OTP sent to ${challenge.delivery_target || ''}`);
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
      setSignupSuccess(res.message);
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

  const handleSignupSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setCredError(null);
    setSignupSuccess(null);
    setIsSubmitting(true);
    try {
      const res = await signupUser({
        full_name: bootstrapName,
        email: bootstrapEmail,
        password,
        role: signupRole,
        username: username.trim() || undefined,
      });
      setChallengeId(res.challenge_id);
      setMaskedTarget(res.delivery_target);
      setGeneratedOtp(res.dev_otp || '');
      setOtpValue('');
      setOtpStatus('idle');
      setOtpMessage(res.message);
      setStep('signup-otp');
      setBootstrapName('');
      setBootstrapEmail('');
      setPassword('');
    } catch (err) {
      setCredError(err instanceof Error ? err.message : 'Signup failed.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSignupOtpComplete = async (code: string) => {
    if (!challengeId || isSubmitting) return;
    setIsSubmitting(true);
    try {
      const res = await verifySignupOtp(challengeId, code);
      setOtpStatus('success');
      setOtpMessage(res.message);
      setSignupSuccess(res.message);
    } catch (err) {
      setOtpStatus('error');
      setOtpMessage(
        err instanceof Error ? err.message : 'Invalid signup OTP. Check the 6-digit code.'
      );
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleCredentialsSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setCredError(null);
    setSignupSuccess(null);
    setIsSubmitting(true);
    try {
      const trustedToken = rememberDevice ? getTrustedDeviceToken(username) : null;
      const challenge = await loginWithCredentials(username, password, trustedToken);
      if (challenge.status === 'authenticated' && challenge.access_token && challenge.user) {
        login(challenge);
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
      setOtpMessage('A new code has been sent.');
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
    <dialog ref={dialog} className="access-panel bg-white text-[#0F172A]"
      aria-labelledby="access-title" aria-busy={isSubmitting}
      onCancel={e => { e.preventDefault(); if (!isSubmitting) onClose(); }}
      onClick={e => {
        const box = e.currentTarget.getBoundingClientRect();
        if (!isSubmitting && (e.clientX < box.left || e.clientX > box.right ||
            e.clientY < box.top || e.clientY > box.bottom) && e.detail) onClose();
      }}>
      <button
        type="button"
        onClick={onClose} disabled={isSubmitting}
        aria-label="Close login modal"
        className="absolute top-4 right-4 p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 cursor-pointer transition-colors"
      >
        <X className="w-4 h-4" />
      </button>

      {step !== 'otp' && (
        <div className="flex items-center gap-3 pb-4 mb-5 border-b border-slate-100">
          <div className="flex-1">
            <div className="access-brand">DRISHTI · Secure access</div>
            <h3 id="access-title">
              {needsBootstrap
                ? 'Initialize Security Auditor'
                : step === 'signup' || step === 'signup-otp'
                ? 'Request Access (Sign Up)'
                : step === 'forgot' || step === 'forgot-verify'
                ? 'Reset Account Password'
                : 'Sign in to your account'}
            </h3>
            <p className="text-xs text-slate-500">
              {needsBootstrap
                ? 'Database is empty. Register the first Security Auditor.'
                : step === 'signup'
                ? 'Submit details to receive your email verification OTP'
                : step === 'signup-otp'
                ? 'Enter the 6-digit OTP sent to your email'
                : step === 'forgot' || step === 'forgot-verify'
                ? 'Verify your registered email OTP to set a new password'
                : 'Use your registered username or email.'}
            </p>
          </div>
        </div>
      )}

      {!needsBootstrap && (step === 'credentials' || step === 'signup') && (
        <div className="grid grid-cols-2 gap-1.5 p-1 rounded-xl bg-slate-100 mb-4">
          <button
            type="button"
            onClick={() => {
              setStep('credentials');
              setCredError(null);
              setSignupSuccess(null);
            }}
            className={`py-1.5 rounded-lg text-xs font-mono font-semibold transition-all cursor-pointer ${
              step === 'credentials'
                ? 'bg-white text-[#0F172A] shadow-2xs'
                : 'text-slate-500 hover:text-slate-800'
            }`}
          >
            Sign In
          </button>
          <button
            type="button"
            onClick={() => {
              setStep('signup');
              setCredError(null);
              setSignupSuccess(null);
            }}
            className={`py-1.5 rounded-lg text-xs font-mono font-semibold transition-all cursor-pointer ${
              step === 'signup'
                ? 'bg-white text-[#0F172A] shadow-2xs'
                : 'text-slate-500 hover:text-slate-800'
            }`}
          >
            Sign Up
          </button>
        </div>
      )}

      {needsBootstrap ? (
        <form onSubmit={handleBootstrapSubmit} className="space-y-3">
          <input
            type="text"
            required
            value={bootstrapName}
            onChange={(e) => setBootstrapName(e.target.value)}
            placeholder="Full Name *"
            className="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl px-3 py-2 text-xs font-mono text-[#0F172A] focus:outline-none"
          />
          <input
            type="text"
            required
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            placeholder="Username *"
            className="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl px-3 py-2 text-xs font-mono text-[#0F172A] focus:outline-none"
          />
          <input
            type="email"
            required
            value={bootstrapEmail}
            onChange={(e) => setBootstrapEmail(e.target.value)}
            placeholder="Mandatory Email *"
            className="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl px-3 py-2 text-xs font-mono text-[#0F172A] focus:outline-none"
          />
          <input
            type="tel"
            required
            value={bootstrapPhone}
            onChange={(e) => setBootstrapPhone(e.target.value)}
            placeholder="Mandatory Phone Number *"
            className="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl px-3 py-2 text-xs font-mono text-[#0F172A] focus:outline-none"
          />
          <PasswordField
            value={password}
            onChange={setPassword}
            minLength={6}
            autoComplete="new-password"
            placeholder="Password * (min 6 chars)"
            showLeadingIcon={false}
            inputClassName="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl pl-3 pr-11 py-2 text-xs font-mono text-[#0F172A] focus:outline-none"
          />
          {credError && (
            <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-xs font-mono text-red-700">
              {credError}
            </div>
          )}
          <button
            type="submit"
            disabled={isSubmitting}
            className="w-full py-2.5 rounded-xl bg-[#C2410C] hover:bg-[#9A3412] disabled:opacity-60 text-white text-xs font-mono font-bold uppercase tracking-wider flex items-center justify-center gap-2 cursor-pointer transition-colors"
          >
            {isSubmitting ? 'Initializing...' : 'Register & Send OTP'}
            <ArrowRight className="w-4 h-4" />
          </button>
        </form>
      ) : step === 'signup' ? (
        <form onSubmit={handleSignupSubmit} className="space-y-3">
          <input
            type="text"
            required
            value={bootstrapName}
            onChange={(e) => setBootstrapName(e.target.value)}
            placeholder="Full Name *"
            className="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl px-3 py-2 text-xs font-mono text-[#0F172A] focus:outline-none"
          />
          <input
            type="email"
            required
            value={bootstrapEmail}
            onChange={(e) => setBootstrapEmail(e.target.value)}
            placeholder="Email Address *"
            className="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl px-3 py-2 text-xs font-mono text-[#0F172A] focus:outline-none"
          />
          <select
            value={signupRole}
            onChange={(e) => setSignupRole(e.target.value as 'operator' | 'analyst')}
            className="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl px-3 py-2 text-xs font-mono text-[#0F172A] focus:outline-none"
          >
            <option value="operator">Command Centre</option>
            <option value="analyst">AI Analyst</option>
          </select>
          <PasswordField
            value={password}
            onChange={setPassword}
            minLength={6}
            autoComplete="new-password"
            placeholder="Password * (min 6 chars)"
            showLeadingIcon={false}
            inputClassName="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl pl-3 pr-11 py-2 text-xs font-mono text-[#0F172A] focus:outline-none"
          />
          {credError && (
            <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-xs font-mono text-red-700">
              {credError}
            </div>
          )}
          {signupSuccess && (
            <div className="p-2.5 rounded-lg bg-emerald-50 border border-emerald-200 text-xs font-mono text-emerald-800">
              {signupSuccess}
            </div>
          )}
          <button
            type="submit"
            disabled={isSubmitting}
            className="w-full py-2.5 rounded-xl bg-[#1D4ED8] hover:bg-[#1E40AF] disabled:opacity-60 text-white text-xs font-mono font-bold uppercase tracking-wider flex items-center justify-center gap-2 cursor-pointer transition-colors"
          >
            {isSubmitting ? 'Sending OTP...' : 'Sign Up & Send OTP'}
            <ArrowRight className="w-4 h-4" />
          </button>
        </form>
      ) : step === 'signup-otp' ? (
        <div className="flex flex-col items-center gap-4">
          <div className="w-full p-3 rounded-xl bg-blue-50 border border-blue-200 flex items-start gap-2.5 text-xs">
            <MailCheck className="w-4 h-4 text-[#1D4ED8] shrink-0 mt-0.5" />
            <div className="flex-1 min-w-0">
              <div className="font-semibold text-slate-900">
                Verification OTP sent to {maskedTarget}
              </div>
              {generatedOtp && (
                <div className="font-mono text-[11px] text-slate-700 mt-0.5">
                  Code:{' '}
                  <strong className="px-1.5 py-0.5 rounded bg-white border border-blue-300 select-all">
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
            onComplete={handleSignupOtpComplete}
          />

          {otpMessage && (
            <p
              className={`text-xs font-mono text-center ${
                otpStatus === 'error'
                  ? 'text-red-600'
                  : otpStatus === 'success'
                  ? 'text-emerald-700 font-bold'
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
              }}
              className="text-slate-500 hover:text-[#0F172A] cursor-pointer"
            >
              ← Back to Sign In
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
      ) : step === 'credentials' ? (
        <form onSubmit={handleCredentialsSubmit} className="space-y-4">
          <div>
            <label className="block text-xs font-mono font-semibold text-slate-700 mb-1.5">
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
                className="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl pl-9 pr-3 py-2 text-xs font-mono text-[#0F172A] focus:outline-none"
              />
            </div>
          </div>

          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label className="block text-xs font-mono font-semibold text-slate-700">
                Password
              </label>
              <button
                type="button"
                onClick={() => {
                  setCredError(null);
                  setSignupSuccess(null);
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
              className="w-4 h-4 rounded border-slate-300 text-[#1D4ED8] focus:ring-[#1D4ED8]"
            />
            <span>Stay signed in for 3 days. Uncheck on shared devices.</span>
          </label>

          {signupSuccess && (
            <div className="p-2.5 rounded-lg bg-emerald-50 border border-emerald-200 text-xs font-mono text-emerald-800">
              {signupSuccess}
            </div>
          )}

          {credError && (
            <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-xs font-mono text-red-700">
              {credError}
            </div>
          )}

          <button
            type="submit"
            disabled={isSubmitting}
            className="w-full py-2.5 rounded-xl bg-[#C2410C] hover:bg-[#9A3412] disabled:opacity-60 text-white text-xs font-mono font-bold uppercase tracking-wider flex items-center justify-center gap-2 cursor-pointer transition-colors"
          >
            {isSubmitting ? 'Verifying...' : 'Continue'}
            <ArrowRight className="w-4 h-4" />
          </button>
        </form>
      ) : step === 'forgot' ? (
        <form onSubmit={handleForgotSubmit} className="space-y-4">
          <div>
            <label className="block text-xs font-mono font-semibold text-slate-700 mb-1.5">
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
                className="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl pl-9 pr-3 py-2 text-xs font-mono text-[#0F172A] focus:outline-none"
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
            className="w-full py-2.5 rounded-xl bg-[#1D4ED8] hover:bg-[#1E40AF] disabled:opacity-60 text-white text-xs font-mono font-bold uppercase tracking-wider flex items-center justify-center gap-2 cursor-pointer transition-colors"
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
            inputClassName="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl pl-3 pr-11 py-2 text-xs font-mono text-[#0F172A] focus:outline-none"
          />
          <PasswordField
            value={confirmPassword}
            onChange={setConfirmPassword}
            minLength={6}
            autoComplete="new-password"
            ariaLabel="Confirm New Password"
            placeholder="Confirm New Password *"
            showLeadingIcon={false}
            inputClassName="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl pl-3 pr-11 py-2 text-xs font-mono text-[#0F172A] focus:outline-none"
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
            className="w-full py-2.5 rounded-xl bg-[#C2410C] hover:bg-[#9A3412] disabled:opacity-60 text-white text-xs font-mono font-bold uppercase tracking-wider cursor-pointer"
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
        <IdentityChallenge
          method={authMethod} target={maskedTarget} fallbackAvailable={fallbackAvailable}
          busy={isSubmitting} status={otpStatus} message={otpMessage} value={otpValue}
          onVerify={handleOtpComplete} onResend={handleResendOtp}
          onChange={(code) => {
            setOtpValue(code);
            setOtpStatus('idle');
            setOtpMessage(null);
          }}
          onBack={() => {
            setStep('credentials');
            setOtpValue('');
            setOtpStatus('idle');
            setOtpMessage(null);
          }}
        />
      )}
      {isSubmitting && step !== 'otp' && <div role="status" className="access-progress">Verifying…</div>}
    </dialog>
  );
}
