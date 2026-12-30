import React, { useEffect, useMemo, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import LiquidDrag, { type LiquidDragItem } from './reactbits/LiquidDrag';
import CodeSlots from './reactbits/CodeSlots';
import GlassSurface from './reactbits/GlassSurface';
import ProfileCard from './reactbits/ProfileCard';
import { PortalFooter } from './PortalLayout';
import { DrishtiLoadingOverlay } from './DrishtiLoadingOverlay';
import { useAuth } from '../context/AuthContext';
import {
  bootstrapFirstAdmin,
  confirmPasswordReset,
  fetchBootstrapStatus,
  getTrustedDeviceToken,
  loginWithCredentials,
  mapBackendRoleToFrontend,
  requestPasswordReset,
  resendOtpChallenge,
  saveTrustedDeviceToken,
  signupUser,
  verifyOtpChallenge,
  verifySignupOtp,
} from '../services/securityApi';
import {
  ArrowRight,
  ChevronDown,
  Lock,
  MailCheck,
  Menu,
  RefreshCw,
  User,
  X,
} from 'lucide-react';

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
      className="hidden sm:flex flex-col items-end leading-tight sa-tabular"
      aria-label="Current India Standard Time and date"
    >
      <span className="text-[13px] font-semibold text-[#172C41]">{timeStr} IST</span>
      <span className="text-[11px] text-[#465E73]">{dateStr}</span>
    </div>
  );
};

interface TeamMember {
  name: string;
  role: string;
  handle: string;
  badge?: string;
  backdropColor: string;
  responsibilities: string;
  thought: string;
  linkedinUrl: string;
  githubUrl: string;
  portfolioUrl?: string;
}

const TEAM_MEMBERS: TeamMember[] = [
  {
    name: 'Aryan Gupta',
    role: 'Cybersecurity & Implementation Lead',
    handle: 'aryxan',
    badge: 'Team Leader',
    backdropColor: '#1e3a8a',
    responsibilities:
      'System architecture, cybersecurity, network security, FastAPI backend, authentication, RBAC, audit logs, deployment & overall integration.',
    thought:
      '“In national-grade surveillance, a single breached camera can expose the entire network. That is why I architected DRISHTI around zero-trust device authentication, FastAPI RBAC, immutable audit logs, and instant camera quarantine—so even if one node is compromised, the rest of the mission stays protected and operational.”',
    portfolioUrl: 'https://aryangupta2311.me',
    linkedinUrl: 'https://www.linkedin.com/in/aryangupta2311/',
    githubUrl: 'https://github.com/aryxan',
  },
  {
    name: 'Diamond Taneja',
    role: 'Computer Vision & OpenCV',
    handle: 'tanejadiamond-cpu',
    backdropColor: '#065f46',
    responsibilities:
      'CCTV/RTSP ingestion, object detection, multi-object tracking, event detection & computer vision pipeline.',
    thought:
      '“Raw CCTV footage is passive until machines can interpret it in real time. My focus in Computer Vision is building low-latency OpenCV ingestion, multi-object tracking, and anomaly detection pipelines that turn hours of blind multi-camera video into instant, structured security events operators can actually act on.”',
    linkedinUrl: 'https://www.linkedin.com/in/diamond-taneja-472781372/',
    githubUrl: 'https://github.com/tanejadiamond-cpu',
  },
  {
    name: 'Dhairya Gumbhir',
    role: 'AI/ML & OSINT',
    handle: 'dhairyagumbhir',
    backdropColor: '#4c1d95',
    responsibilities:
      'AI models, Ollama local inference, threat scoring, OSINT fusion, RAG & intelligence analysis.',
    thought:
      '“Alerts without context only overwhelm operators during high-stakes moments. By combining locally hosted Ollama models, RAG, and OSINT fusion with geospatial and public feeds, I ensure DRISHTI explains why an event matters—giving human teams clear, verifiable threat scores in seconds.”',
    linkedinUrl: 'https://www.linkedin.com/in/dhairyagumbhir/',
    githubUrl: 'https://github.com/gumbhirdhairya-rgb',
  },
  {
    name: 'Balgopal Rai Singh',
    role: 'Frontend — Command Center',
    handle: 'gopal12390',
    backdropColor: '#9a3412',
    responsibilities:
      'Live surveillance dashboard, camera feeds, geospatial maps, real-time alerts & situational awareness.',
    thought:
      '“During live incidents, every second counts and cluttered screens cost attention. I designed the Command Center to bring live camera telecasts, tactical OpenStreetMap radar, and WebSocket alerts into one calm, responsive workspace so operators can monitor and respond without cognitive overload.”',
    linkedinUrl: 'https://www.linkedin.com/in/balgopal-rai-singh-0b446337a/',
    githubUrl: 'https://github.com/gopal12390',
  },
  {
    name: 'Anish Vaddan',
    role: 'Frontend — Intelligence & Investigation',
    handle: 'AnishVaddan',
    backdropColor: '#881337',
    responsibilities:
      'Investigation dashboard, evidence management, timeline reconstruction, entity tracking & AI-assisted investigation.',
    thought:
      '“Detection is only half the battle because verified action requires irrefutable proof. I built the Intelligence & Investigation experience to connect cross-camera entity timelines, SHA-256 evidence integrity, and AI summaries so investigators can trace subjects and reconstruct incidents effortlessly.”',
    linkedinUrl: 'https://www.linkedin.com/in/anish-vaddan-020775387/',
    githubUrl: 'https://github.com/AnishVaddan',
  },
];

interface LandingPageProps {
  onAuthenticated: () => void;
}

export const LandingPage: React.FC<LandingPageProps> = ({ onAuthenticated }) => {
  const { login } = useAuth();
  const [activeSlide, setActiveSlide] = useState(0);
  const [isLoginOpen, setIsLoginOpen] = useState(false);
  const [activeSection, setActiveSection] = useState<'showcase' | 'about' | 'team'>('showcase');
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
        setActiveSection('showcase');
      }
    };

    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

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
  const [generatedOtp, setGeneratedOtp] = useState<string>('');
  const [otpValue, setOtpValue] = useState<string>('');
  const [otpStatus, setOtpStatus] = useState<'idle' | 'error' | 'success'>('idle');
  const [otpMessage, setOtpMessage] = useState<string | null>(null);
  const [rememberDevice, setRememberDevice] = useState<boolean>(false);

  const slides: LiquidDragItem[] = useMemo(
    () => [
      {
        title: 'NATIONAL GRID',
        background: '#060c24',
        color: '#e0f2fe',
        imageScale: 1.08,
        alt: 'Pan-India multi-camera intelligence & situational awareness mesh',
        image: '/slides/india-grid.jpg',
      },
      {
        title: 'LIVE TELECAST',
        background: '#0f172a',
        color: '#f1f5f9',
        imageScale: 1.08,
        alt: 'Multi-camera CCTV matrix with real-time telemetry & WebSocket sync',
        image: '/slides/cctv-matrix.jpg',
      },
      {
        title: 'VISION PIPELINE',
        background: '#e2e8f0',
        color: '#0f172a',
        imageScale: 1.06,
        alt: 'Real-time OpenCV detection, pose tracking & person re-identification',
        image: '/slides/cv-detection.png',
      },
      {
        title: 'THREAT ENGINE',
        background: '#fee2e2',
        color: '#450a0a',
        imageScale: 1.05,
        alt: 'Explainable AI threat scoring and Neon incident persistence',
        image: '/slides/threat-engine.jpg',
      },
      {
        title: 'EDGE NODE',
        background: '#fef3c7',
        color: '#451a03',
        imageScale: 1.05,
        alt: 'Mobile camera node relay into ZONE-ENTRY-A',
        image: '/slides/edge-node.jpg',
      },
      {
        title: 'FORENSIC PORTAL',
        background: '#e0f2fe',
        color: '#082f49',
        imageScale: 1.05,
        alt: 'Evidence SHA-256 verification and OSINT correlation',
        image: '/slides/forensic-portal.jpg',
      },
    ],
    []
  );

  const handleOpenLogin = async () => {
    setCredError(null);
    setIsLoginOpen(true);
    try {
      const status = await fetchBootstrapStatus();
      setNeedsBootstrap(status.needs_bootstrap);
    } catch {
      setNeedsBootstrap(false);
    }
  };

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
      setOtpValue('');
      setOtpStatus('idle');
      setOtpMessage(`6-digit OTP dispatched to ${challenge.delivery_target || ''}`);
      setStep('otp');
    } catch (err) {
      setCredError(err instanceof Error ? err.message : 'Failed to initialize Security Auditor.');
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleCloseLogin = () => {
    setIsLoginOpen(false);
    setCredError(null);
    setSignupSuccess(null);
    setStep('credentials');
    setChallengeId('');
    setGeneratedOtp('');
    setOtpValue('');
    setOtpStatus('idle');
    setOtpMessage(null);
    setResetIdentifier('');
    setNewPassword('');
    setConfirmPassword('');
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
    if (!challengeId) return;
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
        onAuthenticated();
        return;
      }
      setChallengeId(challenge.challenge_id || '');
      setMaskedTarget(challenge.delivery_target || '');
      setGeneratedOtp(challenge.dev_otp || '');
      setOtpValue('');
      setOtpStatus('idle');
      setOtpMessage(`6-digit OTP dispatched to ${challenge.delivery_target || ''}`);
      setStep('otp');
    } catch (err) {
      setCredError(err instanceof Error ? err.message : 'Authentication failed.');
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
      setOtpMessage(`New 6-digit OTP dispatched to ${challenge.delivery_target || ''}`);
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
          session_expires_at: verified.expires_at,
        }
      );
      setOtpStatus('success');
      setOtpMessage('OTP verified. Entering Command Center...');
      window.setTimeout(() => {
        onAuthenticated();
      }, 650);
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
    <div className="min-h-screen bg-slate-950 text-slate-100 font-sans scroll-smooth overflow-x-clip">
      {/* Level 1 — Utility Bar & Level 2 — Brand Header (matches Command Center PortalHeader) */}
      <div className="w-full">
        {/* Level 1 — Utility Bar */}
        <div className="bg-[#E8EEF5] text-[#10365B] border-b border-[#D9E2EC]">
          <div className="max-w-[1600px] mx-auto px-4 sm:px-6 lg:px-8 min-h-[34px] py-1 flex flex-wrap items-center justify-between gap-2 text-[12px]">
            <div className="flex items-center gap-2.5 min-w-0">
              <span className="font-semibold text-[#10365B] whitespace-nowrap">
                Team Netravyuh
              </span>
              <span className="w-px h-3.5 bg-[#B7C7D8] hidden sm:inline-block" aria-hidden="true" />
              <span className="hidden sm:inline text-[#334E68] truncate">
                Thapar Institute of Engineering &amp; Technology, Patiala
              </span>
            </div>

            <div className="flex items-center gap-3 shrink-0">
              <a
                href="#showcase"
                className="text-[#10365B] hover:underline font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-[#175999] rounded px-1"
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
        <header className="bg-white border-b border-[#D9E2EC]">
          <div className="max-w-[1600px] mx-auto px-4 sm:px-6 lg:px-8 min-h-[76px] py-3 flex flex-wrap items-center justify-between gap-4">
            {/* Left: Logo + Brand Name + Subtitle */}
            <a href="#showcase" className="flex items-center gap-3.5 min-w-0 shrink-0">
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
                  Team Netravyuh • SEVA FIRST 2026
                </div>
              </div>
            </a>

            {/* Right: Clock + Operator Login */}
            <div className="flex items-center gap-2.5 sm:gap-3.5 flex-wrap">
              <LandingClock />
              <span className="hidden sm:inline-block w-px h-6 bg-[#D9E2EC]" aria-hidden="true" />
              <button
                type="button"
                onClick={handleOpenLogin}
                className="h-9 px-4 inline-flex items-center gap-1.5 rounded-[8px] bg-[#10365B] hover:bg-[#175999] text-white text-[13px] font-semibold transition-colors shadow-2xs cursor-pointer"
              >
                Operator Login
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </header>
      </div>

      {/* Level 3 — Sticky Solid Navy Primary Navigation Bar */}
      <nav
        aria-label="Primary navigation"
        className="sticky top-0 z-30 bg-[#10365B] text-white border-b border-[#0A2036] shadow-xs"
      >
        <div className="max-w-[1600px] mx-auto px-4 sm:px-6 lg:px-8">
          {/* Mobile toggle row */}
          <div className="flex lg:hidden items-center justify-between h-12">
            <span className="text-[14px] font-medium text-white">
              {activeSection === 'about'
                ? 'About Netravyuh'
                : activeSection === 'team'
                  ? 'Meet Our Team'
                  : 'Showcase'}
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
              { id: 'showcase' as const, label: 'Showcase' },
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
                  <span>{item.label}</span>
                </a>
              );
            })}
          </div>

          {/* Mobile collapsible nav */}
          {mobileNavOpen && (
            <div className="lg:hidden pb-3 pt-1 border-t border-white/15 flex flex-col gap-1">
              {[
                { id: 'showcase' as const, label: 'Showcase' },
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

      {/* Section 1: Full-Screen LiquidDrag Showcase */}
      <section id="showcase" className="relative w-full h-[calc(100vh-162px)] min-h-[540px] overflow-hidden">
        <div className="absolute inset-0 w-full h-full">
          <LiquidDrag
            items={slides}
            initialIndex={0}
            duration={0.85}
            autoPlayMs={4000}
            dragSensitivity={1}
            distortion={1}
            dispersion={1}
            shine={1}
            titleSize={0.76}
            imageSize={0.76}
            rotateImages={false}
            fontFamily="Poppins, Helvetica Neue, Arial, sans-serif"
            fontWeight={700}
            maxDpr={2}
            draggable
            keyboard
            showArrows
            loop
            style={{ aspectRatio: 'auto', width: '100%', height: '100%' }}
            onIndexChange={setActiveSlide}
          />
        </div>

        {/* Bottom Slide Status Pill + Scroll Prompt */}
        <div className="absolute bottom-4 inset-x-3 z-20 pointer-events-none">
          <div className="w-full flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 pointer-events-auto">
            <GlassSurface
              width="auto"
              height={44}
              borderRadius={22}
              tint="auto"
              tintOpacity={0.72}
              frost={10}
              refraction={1}
              depth={16}
              shine={1}
              shadow={0.4}
              elasticity={0.8}
              followPointer
            >
              <div className="px-5 flex items-center gap-3 text-xs font-mono whitespace-nowrap">
                <span className="font-bold">
                  {activeSlide + 1}/{slides.length} • {slides[activeSlide]?.title}
                </span>
                <span className="opacity-40 hidden sm:inline">|</span>
                <span className="opacity-80 hidden sm:inline">{slides[activeSlide]?.alt}</span>
              </div>
            </GlassSurface>

            <a
              href="#about"
              className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-slate-950/70 hover:bg-slate-950 text-white text-xs font-mono backdrop-blur-md border border-white/15 transition-colors shadow-md"
            >
              <span>Scroll to explore Team Netravyuh</span>
              <ChevronDown className="w-4 h-4 animate-bounce" />
            </a>
          </div>
        </div>
      </section>

      {/* Section 2: About Team Netravyuh (Clean Editorial Paragraph, No Tiles) */}
      <section
        id="about"
        className="py-20 sm:py-24 px-4 sm:px-8 bg-[#F8FAFC] text-[#0F172A] border-t border-slate-200"
      >
        <motion.div
          initial={{ opacity: 0, y: 28 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, amount: 0.2 }}
          transition={{ duration: 0.55, ease: 'easeOut' }}
          className="max-w-4xl mx-auto space-y-6"
        >
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-[#1D4ED8]/10 text-[#1D4ED8] border border-[#1D4ED8]/20 text-xs font-mono font-bold uppercase tracking-wider">
            SEVA FIRST Innovation Challenge 2026 • Team NETRAVYUH
          </div>
          <h2 className="text-3xl sm:text-4xl font-heading font-bold tracking-tight text-[#0F172A]">
            About Team Netravyuh &amp; Our Vision
          </h2>
          <div className="space-y-5 text-base sm:text-lg text-slate-700 leading-relaxed">
            <p>
              <strong className="text-[#0F172A]">Team Netravyuh</strong> is a five-member engineering collective from Thapar Institute of Engineering and Technology, Patiala, competing in the{' '}
              <strong className="text-[#0F172A]">SEVA FIRST Innovation Challenge 2026</strong>. Driven by a shared commitment to public safety and resilient critical infrastructure, we came together across cybersecurity, computer vision, AI/ML, and real-time systems engineering to solve one of modern security&apos;s hardest operational bottlenecks: turning overwhelming, fragmented camera streams into timely, verifiable intelligence.
            </p>
            <p>
              Our flagship platform, <strong className="text-[#0F172A]">DRISHTI</strong> (
              <em>Dynamic Real-Time Intelligence &amp; Surveillance for Holistic Threat Identification</em>), reimagines conventional CCTV networks that leave operators manually scrubbing isolated feeds and stitching together external context. Our vision is a unified, retrofit-ready{' '}
              <strong className="text-[#1D4ED8]">Detect → Alert → Investigate → Respond</strong> architecture that combines multi-camera OpenCV tracking, authorized person re-identification, OSINT context fusion (maps, weather, public alerts), and locally hosted explainable AI inside a zero-trust security perimeter—prioritizing critical incidents for human verification so operators and investigators can act faster without surrendering control to autonomous enforcement.
            </p>
          </div>
        </motion.div>
      </section>

      {/* Section 3: About Development Team (React Bits ProfileCard, Caption Only) */}
      <section
        id="team"
        className="pt-20 sm:pt-24 pb-32 sm:pb-40 px-4 sm:px-8 bg-slate-950 text-white border-t border-slate-800"
      >
        <div className="max-w-6xl mx-auto space-y-12">
          <motion.div
            initial={{ opacity: 0, y: 24 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, amount: 0.2 }}
            transition={{ duration: 0.5, ease: 'easeOut' }}
            className="flex flex-col md:flex-row md:items-end justify-between gap-4"
          >
            <div className="space-y-3 max-w-2xl">
              <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-white/10 text-sky-300 border border-white/15 text-xs font-mono font-bold uppercase tracking-wider">
                About Development Team • 5 Engineers
              </div>
              <h2 className="text-3xl sm:text-4xl font-heading font-bold tracking-tight text-white">
                Meet Team Netravyuh
              </h2>
              <p className="text-sm sm:text-base text-slate-300">
                Each member owns a dedicated layer of DRISHTI—from zero-trust backend security and OpenCV ingestion to explainable AI, live Command Center operations, and forensic investigation.
              </p>
            </div>

            <button
              type="button"
              onClick={handleOpenLogin}
              className="self-start md:self-auto inline-flex items-center gap-2 px-5 py-2.5 rounded-full bg-[#1D4ED8] hover:bg-[#1E40AF] text-white text-xs font-semibold shadow-sm transition-all cursor-pointer"
            >
              Launch Command Center
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </motion.div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-8 justify-items-center">
            {TEAM_MEMBERS.map((member, idx) => (
              <motion.div
                key={member.name}
                initial={{ opacity: 0, y: 28 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.12 }}
                transition={{ duration: 0.45, delay: idx * 0.08, ease: 'easeOut' }}
                className="w-full max-w-[340px] flex flex-col gap-3"
              >
                <ProfileCard
                  name={member.name}
                  title={member.role}
                  badge={member.badge}
                  caption={member.thought}
                  contactText="LinkedIn"
                  secondaryContactText="GitHub"
                  tertiaryContactText={member.portfolioUrl ? 'Portfolio' : undefined}
                  backdropColor={member.backdropColor}
                  holo={0.8}
                  glare={0.5}
                  tiltStrength={10}
                  parallax={8}
                  radius={16}
                  enableTilt={true}
                  intro={true}
                  showUserInfo={true}
                  theme="dark"
                  onContactClick={() =>
                    window.open(member.linkedinUrl, '_blank', 'noopener,noreferrer')
                  }
                  onSecondaryContactClick={() =>
                    window.open(member.githubUrl, '_blank', 'noopener,noreferrer')
                  }
                  onTertiaryContactClick={
                    member.portfolioUrl
                      ? () => window.open(member.portfolioUrl, '_blank', 'noopener,noreferrer')
                      : undefined
                  }
                />
              </motion.div>
            ))}
          </div>
        </div>
      </section>

      {/* Professional Footer */}
      <PortalFooter
        navLinks={[
          { label: 'Showcase', href: '#showcase' },
          { label: 'About Netravyuh', href: '#about' },
          { label: 'Meet Our Team', href: '#team' },
          { label: 'Operator Login', onClick: handleOpenLogin },
        ]}
      />

      {/* Smooth Operator Login + CodeSlots OTP Modal Popup */}
      <AnimatePresence>
        {isLoginOpen && (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.2 }}
            className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/55 backdrop-blur-sm"
            onClick={handleCloseLogin}
          >
            <motion.div
              initial={{ opacity: 0, scale: 0.94, y: 14 }}
              animate={{ opacity: 1, scale: 1, y: 0 }}
              exit={{ opacity: 0, scale: 0.95, y: 10 }}
              transition={{ type: 'spring', duration: 0.38, bounce: 0.18 }}
              onClick={(e) => e.stopPropagation()}
              className="bg-white border border-slate-200 rounded-2xl max-w-md w-full p-6 sm:p-7 shadow-2xl relative text-[#0F172A]"
            >
              <button
                type="button"
                onClick={handleCloseLogin}
                aria-label="Close login modal"
                className="absolute top-4 right-4 p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 cursor-pointer transition-colors"
              >
                <X className="w-4 h-4" />
              </button>

              <div className="flex items-center gap-3 pb-4 mb-5 border-b border-slate-100">
                <div className="flex-1">
                  <h3 className="text-base font-bold font-heading text-[#0F172A] uppercase">
                    {needsBootstrap
                      ? 'Initialize Security Auditor'
                      : step === 'signup' || step === 'signup-otp'
                      ? 'Request Access (Sign Up)'
                      : step === 'forgot' || step === 'forgot-verify'
                      ? 'Reset Account Password'
                      : 'Security Auditor Access'}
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
                      : step === 'credentials'
                      ? 'Step 1 of 2: Registered Credentials'
                      : 'Step 2 of 2: 6-Digit OTP Verification'}
                  </p>
                </div>
              </div>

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
                  <input
                    type="password"
                    required
                    minLength={6}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Password * (min 6 chars)"
                    className="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl px-3 py-2 text-xs font-mono text-[#0F172A] focus:outline-none"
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
                  <input
                    type="password"
                    required
                    minLength={6}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Password * (min 6 chars)"
                    className="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl px-3 py-2 text-xs font-mono text-[#0F172A] focus:outline-none"
                  />
                  {credError && (
                    <div className="p-2.5 rounded-lg bg-red-50 border border-red-200 text-xs font-mono text-red-700">
                      {credError}
                    </div>
                  )}
                  <label className="flex items-center gap-2 text-xs text-slate-600 cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={rememberDevice}
                      onChange={(e) => setRememberDevice(e.target.checked)}
                      className="w-4 h-4 rounded border-slate-300 text-[#1D4ED8] focus:ring-[#1D4ED8]"
                    />
                    <span>Remember this device for 3 days (skip email OTP)</span>
                  </label>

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

                  <CodeSlots
                    length={6}
                    value={otpValue}
                    status={otpStatus}
                    autoFocus
                    onChange={(code) => {
                      setOtpValue(code);
                      if (otpStatus === 'error') setOtpStatus('idle');
                    }}
                    onComplete={handleSignupOtpComplete}
                    accentColor="#76dcb4"
                    inkColor="#f5f5f5"
                    slotColor="#171719"
                    digitColor="#fafafa"
                    dangerColor="#ff8585"
                    slotSize={44}
                    gap={5}
                    radius={12}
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
                        value={username}
                        onChange={(e) => setUsername(e.target.value)}
                        placeholder="Enter username or registered email"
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
                    <div className="relative">
                      <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                      <input
                        type="password"
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        placeholder="•••••"
                        required
                        autoFocus
                        className="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl pl-9 pr-3 py-2 text-xs font-mono text-[#0F172A] focus:outline-none"
                      />
                    </div>
                  </div>

                  <label className="flex items-center gap-2 text-xs text-slate-600 cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={rememberDevice}
                      onChange={(e) => setRememberDevice(e.target.checked)}
                      className="w-4 h-4 rounded border-slate-300 text-[#1D4ED8] focus:ring-[#1D4ED8]"
                    />
                    <span>Remember this device for 3 days (skip email OTP)</span>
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
                    {isSubmitting ? 'Verifying...' : 'Send 6-Digit OTP'}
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
                    slotSize={42}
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
                    className="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl px-3 py-2 text-xs font-mono text-[#0F172A] focus:outline-none"
                  />
                  <input
                    type="password"
                    required
                    minLength={6}
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    placeholder="Confirm New Password *"
                    className="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl px-3 py-2 text-xs font-mono text-[#0F172A] focus:outline-none"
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
                      slotSize={44}
                      gap={5}
                      radius={12}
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
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
      <DrishtiLoadingOverlay visible={isSubmitting} label="Authenticating DRISHTI..." />
    </div>
  );
};
