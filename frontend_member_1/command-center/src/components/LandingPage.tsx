import React, { useMemo, useState } from 'react';
import { AnimatePresence, motion } from 'motion/react';
import LiquidDrag, { type LiquidDragItem } from './reactbits/LiquidDrag';
import CodeSlots from './reactbits/CodeSlots';
import GlassSurface from './reactbits/GlassSurface';
import {
  Activity,
  ArrowRight,
  Award,
  BrainCircuit,
  ChevronDown,
  Cpu,
  Eye,
  GraduationCap,
  KeyRound,
  Lock,
  MailCheck,
  Radar,
  RefreshCw,
  ShieldCheck,
  User,
  Users,
  X,
} from 'lucide-react';

interface TeamMember {
  name: string;
  role: string;
  badge?: string;
  initials: string;
  accent: string;
  responsibilities: string;
  thought: string;
  linkedinUrl: string;
}

const TEAM_MEMBERS: TeamMember[] = [
  {
    name: 'Aryan Gupta',
    role: 'Cybersecurity & Implementation Lead',
    badge: 'Team Leader',
    initials: 'AG',
    accent: 'from-blue-600 to-indigo-700',
    responsibilities:
      'System architecture, cybersecurity, network security, FastAPI backend, authentication, RBAC, audit logs, deployment & overall integration.',
    thought:
      '“Security cannot be an afterthought in surveillance—every camera, token, and API boundary must stay zero-trust so one compromised node never exposes the mission.”',
    linkedinUrl:
      'https://www.linkedin.com/search/results/people/?keywords=Aryan%20Gupta%20Thapar%20Institute',
  },
  {
    name: 'Diamond Taneja',
    role: 'Computer Vision & OpenCV',
    initials: 'DT',
    accent: 'from-emerald-600 to-teal-700',
    responsibilities:
      'CCTV/RTSP ingestion, object detection, multi-object tracking, event detection & computer vision pipeline.',
    thought:
      '“Turning raw, noisy multi-camera streams into reliable real-time detections means balancing frame-level precision with the speed operators need during live incidents.”',
    linkedinUrl:
      'https://www.linkedin.com/search/results/people/?keywords=Diamond%20Taneja%20Thapar%20Institute',
  },
  {
    name: 'Dhairya Gumbhir',
    role: 'AI/ML & OSINT',
    initials: 'DG',
    accent: 'from-violet-600 to-purple-700',
    responsibilities:
      'AI models, Ollama local inference, threat scoring, OSINT fusion, RAG & intelligence analysis.',
    thought:
      '“Explainable threat scoring and OSINT correlation ensure operators do not just receive an alert—they get the context and reasoning needed to verify and act fast.”',
    linkedinUrl:
      'https://www.linkedin.com/search/results/people/?keywords=Dhairya%20Gumbhir%20Thapar%20Institute',
  },
  {
    name: 'Balgopal Rai Singh',
    role: 'Frontend — Command Center',
    initials: 'BR',
    accent: 'from-amber-600 to-orange-700',
    responsibilities:
      'Live surveillance dashboard, camera feeds, geospatial maps, real-time alerts & situational awareness.',
    thought:
      '“In high-pressure monitoring, clarity saves seconds—the Command Center brings live feeds, tactical maps, and WebSocket alerts into one calm operational view.”',
    linkedinUrl:
      'https://www.linkedin.com/search/results/people/?keywords=Balgopal%20Rai%20Singh%20Thapar%20Institute',
  },
  {
    name: 'Anish Vaddan',
    role: 'Frontend — Intelligence & Investigation',
    initials: 'AV',
    accent: 'from-rose-600 to-red-700',
    responsibilities:
      'Investigation dashboard, evidence management, timeline reconstruction, entity tracking & AI-assisted investigation.',
    thought:
      '“After an alert fires, investigators need verifiable evidence—connecting timelines, entity matches, and AI summaries makes post-incident analysis effortless.”',
    linkedinUrl:
      'https://www.linkedin.com/search/results/people/?keywords=Anish%20Vaddan%20Thapar%20Institute',
  },
];

interface LandingPageProps {
  onAuthenticated: () => void;
}

const LinkedInIcon: React.FC<{ className?: string }> = ({ className = 'w-3.5 h-3.5' }) => (
  <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" className={className}>
    <path d="M19 3a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h14m-.5 15.5v-5.3a3.26 3.26 0 0 0-3.26-3.26c-.85 0-1.84.52-2.28 1.3v-1.11h-2.79v8.37h2.79v-4.93c0-.77.62-1.4 1.39-1.4a1.4 1.4 0 0 1 1.4 1.4v4.93h2.75M6.88 8.56a1.68 1.68 0 0 0 1.68-1.68c0-.93-.75-1.69-1.68-1.69a1.69 1.69 0 0 0-1.69 1.69c0 .93.76 1.68 1.69 1.68m1.39 9.94v-8.37H5.5v8.37h2.77z" />
  </svg>
);

function svgDataUri(svg: string): string {
  return `data:image/svg+xml;utf8,${encodeURIComponent(svg.trim())}`;
}

export const LandingPage: React.FC<LandingPageProps> = ({ onAuthenticated }) => {
  const [activeSlide, setActiveSlide] = useState(0);
  const [isLoginOpen, setIsLoginOpen] = useState(false);

  const [username, setUsername] = useState('operator');
  const [password, setPassword] = useState('');
  const [contact, setContact] = useState('operator@drishti.sec');
  const [credError, setCredError] = useState<string | null>(null);

  const [step, setStep] = useState<'credentials' | 'otp'>('credentials');
  const [generatedOtp, setGeneratedOtp] = useState<string>('');
  const [otpValue, setOtpValue] = useState<string>('');
  const [otpStatus, setOtpStatus] = useState<'idle' | 'error' | 'success'>('idle');
  const [otpMessage, setOtpMessage] = useState<string | null>(null);

  const slides: LiquidDragItem[] = useMemo(
    () => [
      {
        title: 'LIVE TELECAST',
        background: '#dbeafe',
        color: '#0f172a',
        imageScale: 1.06,
        alt: 'Real-time JPEG frame relay and WebSocket alerts',
        image: svgDataUri(`
          <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 420">
            <rect x="40" y="36" width="560" height="348" rx="24" fill="#0f172a" stroke="#1d4ed8" stroke-width="6"/>
            <rect x="72" y="72" width="236" height="148" rx="12" fill="#1e293b" stroke="#3b82f6" stroke-width="2"/>
            <rect x="332" y="72" width="236" height="148" rx="12" fill="#1e293b" stroke="#334155" stroke-width="2"/>
            <circle cx="190" cy="146" r="34" fill="none" stroke="#38bdf8" stroke-width="4" stroke-dasharray="10 6"/>
            <circle cx="190" cy="146" r="10" fill="#10b981"/>
            <rect x="92" y="88" width="94" height="22" rx="6" fill="#1d4ed8"/>
            <text x="103" y="103" fill="#ffffff" font-family="monospace" font-size="11" font-weight="bold">CAM-MOBILE-01</text>
            <rect x="72" y="244" width="496" height="106" rx="12" fill="#111827" stroke="#334155" stroke-width="2"/>
            <rect x="92" y="266" width="160" height="14" rx="4" fill="#10b981" opacity="0.85"/>
            <rect x="92" y="294" width="320" height="12" rx="4" fill="#475569"/>
            <rect x="92" y="318" width="240" height="12" rx="4" fill="#334155"/>
          </svg>
        `),
      },
      {
        title: 'THREAT ENGINE',
        background: '#fee2e2',
        color: '#450a0a',
        imageScale: 1.06,
        alt: 'Explainable AI threat scoring and Neon incident persistence',
        image: svgDataUri(`
          <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 420">
            <rect x="60" y="40" width="520" height="340" rx="24" fill="#1e1b4b" stroke="#dc2626" stroke-width="6"/>
            <path d="M320 88 L412 130 V206 C412 268 370 314 320 334 C270 314 228 268 228 206 V130 Z" fill="#dc2626" fill-opacity="0.2" stroke="#f87171" stroke-width="5"/>
            <path d="M286 206 L310 230 L358 178" fill="none" stroke="#fca5a5" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/>
            <rect x="104" y="90" width="90" height="24" rx="6" fill="#dc2626"/>
            <text x="116" y="106" fill="#fff" font-family="monospace" font-size="12" font-weight="bold">SCORE 92</text>
            <rect x="446" y="292" width="98" height="24" rx="6" fill="#0f172a" stroke="#f87171"/>
            <text x="458" y="308" fill="#fecaca" font-family="monospace" font-size="11" font-weight="bold">NEON SYNC</text>
          </svg>
        `),
      },
      {
        title: 'TACTICAL GIS',
        background: '#dcfce7',
        color: '#052e16',
        imageScale: 1.06,
        alt: 'OpenStreetMap perimeter radar and zone mapping',
        image: svgDataUri(`
          <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 420">
            <rect x="50" y="40" width="540" height="340" rx="24" fill="#064e3b" stroke="#10b981" stroke-width="6"/>
            <circle cx="320" cy="210" r="120" fill="none" stroke="#34d399" stroke-width="2" stroke-opacity="0.5"/>
            <circle cx="320" cy="210" r="76" fill="none" stroke="#34d399" stroke-width="2" stroke-opacity="0.7"/>
            <circle cx="320" cy="210" r="32" fill="#10b981" fill-opacity="0.35" stroke="#6ee7b7" stroke-width="3"/>
            <line x1="160" y1="210" x2="480" y2="210" stroke="#34d399" stroke-width="1.5" stroke-opacity="0.4"/>
            <line x1="320" y1="60" x2="320" y2="360" stroke="#34d399" stroke-width="1.5" stroke-opacity="0.4"/>
            <circle cx="390" cy="150" r="12" fill="#f59e0b" stroke="#fff" stroke-width="3"/>
            <circle cx="250" cy="260" r="12" fill="#ef4444" stroke="#fff" stroke-width="3"/>
          </svg>
        `),
      },
      {
        title: 'EDGE NODE',
        background: '#fef3c7',
        color: '#451a03',
        imageScale: 1.06,
        alt: 'Mobile camera node relay into ZONE-ENTRY-A',
        image: svgDataUri(`
          <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 420">
            <rect x="210" y="34" width="220" height="352" rx="30" fill="#111827" stroke="#d97706" stroke-width="6"/>
            <rect x="232" y="66" width="176" height="266" rx="14" fill="#1f2937"/>
            <circle cx="320" cy="186" r="46" fill="#0f172a" stroke="#f59e0b" stroke-width="4"/>
            <circle cx="320" cy="186" r="18" fill="#fbbf24"/>
            <rect x="260" y="268" width="120" height="28" rx="8" fill="#d97706"/>
            <text x="276" y="286" fill="#fff" font-family="monospace" font-size="12" font-weight="bold">2 FPS JPEG</text>
          </svg>
        `),
      },
    ],
    []
  );

  const issueOtp = () => {
    const code = Math.floor(100000 + Math.random() * 900000).toString();
    setGeneratedOtp(code);
    setOtpValue('');
    setOtpStatus('idle');
    setOtpMessage(`6-digit OTP dispatched to ${contact || 'operator'}`);
  };

  const handleOpenLogin = () => {
    setCredError(null);
    setIsLoginOpen(true);
  };

  const handleCloseLogin = () => {
    setIsLoginOpen(false);
    setCredError(null);
    setStep('credentials');
    setOtpStatus('idle');
    setOtpMessage(null);
  };

  const handleCredentialsSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (username.trim() !== 'operator' || password !== 'admin') {
      setCredError('Invalid credentials. Use username "operator" and password "admin".');
      return;
    }
    setCredError(null);
    issueOtp();
    setStep('otp');
  };

  const handleOtpComplete = async (code: string) => {
    if (code === generatedOtp) {
      setOtpStatus('success');
      setOtpMessage('OTP verified. Entering Command Center...');
      window.setTimeout(() => {
        onAuthenticated();
      }, 650);
    } else {
      setOtpStatus('error');
      setOtpMessage('Invalid OTP. Check the dispatched 6-digit code and try again.');
    }
  };

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 font-sans scroll-smooth overflow-x-hidden">
      {/* Floating GlassSurface Top Navbar */}
      <header className="fixed top-5 inset-x-4 sm:inset-x-8 z-40 pointer-events-none">
        <div className="max-w-6xl mx-auto pointer-events-auto">
          <GlassSurface
            width="100%"
            height={72}
            borderRadius={36}
            tint="auto"
            tintOpacity={0.74}
            refraction={1}
            depth={20}
            zoom={1}
            dispersion={0}
            frost={10}
            shine={1}
            lightAngle={315}
            shadow={0.5}
            elasticity={1}
            followPointer
          >
            <div className="w-full px-4 sm:px-6 flex items-center justify-between gap-4">
              <a href="#showcase" className="flex items-center gap-3">
                <img
                  src="/logo.svg"
                  alt="DRISHTI Logo"
                  className="w-10 h-10 rounded-xl shadow-xs shrink-0"
                />
                <div>
                  <h1 className="text-base font-bold font-heading tracking-wider uppercase leading-tight">
                    DRISHTI
                  </h1>
                  <p className="text-[11px] opacity-75 font-medium hidden sm:block">
                    Team Netravyuh • SEVA FIRST 2026
                  </p>
                </div>
              </a>

              <nav className="hidden md:flex items-center gap-5 text-xs font-semibold">
                <a href="#showcase" className="opacity-80 hover:opacity-100 transition-opacity">
                  Showcase
                </a>
                <a href="#about" className="opacity-80 hover:opacity-100 transition-opacity">
                  About Netravyuh
                </a>
                <a href="#team" className="opacity-80 hover:opacity-100 transition-opacity">
                  Meet Our Team
                </a>
              </nav>

              <div className="flex items-center gap-3 text-xs font-mono">
                <span className="hidden lg:inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-emerald-500/15 text-emerald-700 border border-emerald-500/30 font-semibold">
                  <Activity className="w-3.5 h-3.5" />
                  SYSTEM READY
                </span>
                <button
                  type="button"
                  onClick={handleOpenLogin}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-[#1D4ED8] hover:bg-[#1E40AF] text-white font-semibold transition-all shadow-sm cursor-pointer"
                >
                  Operator Login
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          </GlassSurface>
        </div>
      </header>

      {/* Section 1: Full-Page LiquidDrag Showcase with Extra Top Spacing */}
      <section
        id="showcase"
        className="relative min-h-screen pt-32 pb-10 px-4 sm:px-8 flex flex-col justify-between gap-5 bg-gradient-to-b from-slate-950 via-slate-900 to-slate-950"
      >
        <div className="max-w-6xl w-full mx-auto flex-1 flex flex-col justify-center">
          <div className="relative w-full h-[68vh] min-h-[460px] max-h-[720px] rounded-3xl overflow-hidden border border-white/15 shadow-[0_28px_80px_rgba(0,0,0,0.55)]">
            <LiquidDrag
              items={slides}
              initialIndex={0}
              duration={0.55}
              autoPlayMs={1000}
              dragSensitivity={1}
              distortion={1}
              dispersion={1}
              shine={1}
              titleSize={1}
              imageSize={1}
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
        </div>

        {/* Slide Status Pill + Scroll Prompt */}
        <div className="max-w-6xl w-full mx-auto flex flex-col sm:flex-row items-center justify-between gap-4">
          <GlassSurface
            width="auto"
            height={44}
            borderRadius={22}
            tint="auto"
            tintOpacity={0.7}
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
            className="inline-flex items-center gap-2 text-xs font-mono text-slate-300 hover:text-white transition-colors"
          >
            <span>Scroll to explore Team Netravyuh</span>
            <ChevronDown className="w-4 h-4 animate-bounce" />
          </a>
        </div>
      </section>

      {/* Section 2: About Team Netravyuh & Our Idea */}
      <section
        id="about"
        className="py-20 sm:py-24 px-4 sm:px-8 bg-[#F8FAFC] text-[#0F172A] border-t border-slate-200"
      >
        <div className="max-w-6xl mx-auto space-y-12">
          <div className="max-w-3xl space-y-4">
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-[#1D4ED8]/10 text-[#1D4ED8] border border-[#1D4ED8]/20 text-xs font-mono font-bold uppercase tracking-wider">
              <Award className="w-3.5 h-3.5" />
              SEVA FIRST Innovation Challenge 2026 • Team NETRAVYUH
            </div>
            <h2 className="text-3xl sm:text-4xl font-heading font-bold tracking-tight text-[#0F172A]">
              About Team Netravyuh &amp; The DRISHTI Vision
            </h2>
            <p className="text-base text-slate-600 leading-relaxed">
              <strong className="text-[#0F172A]">DRISHTI</strong> (<em>Dynamic Real-Time Intelligence &amp; Surveillance for Holistic Threat Identification</em>) is an AI-powered multi-camera intelligence and situational awareness platform built by <strong className="text-[#0F172A]">Team Netravyuh</strong> for national security, critical infrastructure protection, and rapid incident investigation.
            </p>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <div className="bg-white border border-slate-200 rounded-2xl p-6 sm:p-7 shadow-sm space-y-3">
              <div className="text-xs font-mono font-bold uppercase tracking-wider text-[#C2410C]">
                The Operational Gap
              </div>
              <h3 className="text-xl font-heading font-bold text-[#0F172A]">
                From Fragmented Feeds to Unified Correlation
              </h3>
              <p className="text-sm text-slate-600 leading-relaxed">
                Modern security environments generate massive volumes of CCTV and RTSP video, yet conventional systems only deliver isolated feeds and basic motion alerts. Security teams are forced to manually scrub hours of footage and stitch together external context across separate tools during critical moments.
              </p>
            </div>

            <div className="bg-white border border-slate-200 rounded-2xl p-6 sm:p-7 shadow-sm space-y-3">
              <div className="text-xs font-mono font-bold uppercase tracking-wider text-[#1D4ED8]">
                Our Core Idea
              </div>
              <h3 className="text-xl font-heading font-bold text-[#0F172A]">
                Detect → Alert → Investigate → Respond
              </h3>
              <p className="text-sm text-slate-600 leading-relaxed">
                DRISHTI unifies real-time Computer Vision, authorized person re-identification, OSINT fusion, and locally hosted AI inside a zero-trust architecture. AI prioritizes and explains threats for <strong>human verification</strong>—assisting operators across two synchronized portals without making autonomous enforcement decisions.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-5">
            <div className="bg-white border border-slate-200 rounded-2xl p-5 shadow-xs space-y-2.5">
              <div className="w-10 h-10 rounded-xl bg-blue-50 text-[#1D4ED8] flex items-center justify-center">
                <Eye className="w-5 h-5" />
              </div>
              <h4 className="text-sm font-heading font-bold text-[#0F172A]">
                Multi-Source CV &amp; Re-ID
              </h4>
              <p className="text-xs text-slate-600 leading-relaxed">
                OpenCV detection, multi-object tracking, and authorized reference-image search across CCTV, drones, body cams, and mobile edge nodes.
              </p>
            </div>

            <div className="bg-white border border-slate-200 rounded-2xl p-5 shadow-xs space-y-2.5">
              <div className="w-10 h-10 rounded-xl bg-violet-50 text-violet-700 flex items-center justify-center">
                <BrainCircuit className="w-5 h-5" />
              </div>
              <h4 className="text-sm font-heading font-bold text-[#0F172A]">
                Local AI &amp; OSINT Fusion
              </h4>
              <p className="text-xs text-slate-600 leading-relaxed">
                Ollama-powered threat scoring and RAG correlate detections with maps, weather, public alerts, and news for explainable summaries.
              </p>
            </div>

            <div className="bg-white border border-slate-200 rounded-2xl p-5 shadow-xs space-y-2.5">
              <div className="w-10 h-10 rounded-xl bg-emerald-50 text-emerald-700 flex items-center justify-center">
                <Cpu className="w-5 h-5" />
              </div>
              <h4 className="text-sm font-heading font-bold text-[#0F172A]">
                Zero-Trust Containment
              </h4>
              <p className="text-xs text-slate-600 leading-relaxed">
                Every camera is authenticated with RBAC, TLS, and audit logs—allowing compromised nodes to be quarantined without exposing the network.
              </p>
            </div>

            <div className="bg-white border border-slate-200 rounded-2xl p-5 shadow-xs space-y-2.5">
              <div className="w-10 h-10 rounded-xl bg-amber-50 text-amber-700 flex items-center justify-center">
                <Radar className="w-5 h-5" />
              </div>
              <h4 className="text-sm font-heading font-bold text-[#0F172A]">
                Dual Operational Portals
              </h4>
              <p className="text-xs text-slate-600 leading-relaxed">
                Real-time Command Center for live monitoring and alerts, paired with an Investigation Portal for timelines and evidence management.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* Section 3: Meet Our Team */}
      <section
        id="team"
        className="py-20 sm:py-24 px-4 sm:px-8 bg-white text-[#0F172A] border-t border-slate-200"
      >
        <div className="max-w-6xl mx-auto space-y-12">
          <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
            <div className="space-y-3 max-w-2xl">
              <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-slate-100 text-slate-700 border border-slate-200 text-xs font-mono font-bold uppercase tracking-wider">
                <Users className="w-3.5 h-3.5 text-[#1D4ED8]" />
                Team Netravyuh • 5 Engineers
              </div>
              <h2 className="text-3xl sm:text-4xl font-heading font-bold tracking-tight text-[#0F172A]">
                Meet Our Team
              </h2>
              <p className="text-sm sm:text-base text-slate-600">
                Built collaboratively across cybersecurity, computer vision, AI/ML, and real-time operational interfaces at Thapar Institute of Engineering and Technology.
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
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
            {TEAM_MEMBERS.map((member) => (
              <article
                key={member.name}
                className="bg-[#F8FAFC] border border-slate-200 rounded-2xl p-6 flex flex-col justify-between gap-5 hover:shadow-lg hover:-translate-y-0.5 transition-all"
              >
                <div className="space-y-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-3.5">
                      <div
                        className={`w-12 h-12 rounded-2xl bg-gradient-to-br ${member.accent} text-white font-heading font-bold text-sm flex items-center justify-center shadow-sm shrink-0`}
                      >
                        {member.initials}
                      </div>
                      <div>
                        <div className="flex items-center gap-2 flex-wrap">
                          <h3 className="text-base font-heading font-bold text-[#0F172A]">
                            {member.name}
                          </h3>
                          {member.badge && (
                            <span className="px-2 py-0.5 rounded-full bg-[#1D4ED8]/10 text-[#1D4ED8] border border-[#1D4ED8]/20 text-[10px] font-mono font-bold uppercase">
                              {member.badge}
                            </span>
                          )}
                        </div>
                        <p className="text-xs font-semibold text-[#1D4ED8] mt-0.5">{member.role}</p>
                      </div>
                    </div>
                  </div>

                  <p className="text-xs text-slate-600 leading-relaxed">
                    <span className="font-semibold text-slate-800">Assigned Scope:</span>{' '}
                    {member.responsibilities}
                  </p>

                  <blockquote className="p-3.5 rounded-xl bg-white border border-slate-200 text-xs italic text-slate-700 leading-relaxed">
                    {member.thought}
                  </blockquote>
                </div>

                <div className="pt-3 border-t border-slate-200 flex items-center justify-between">
                  <span className="text-[11px] font-mono text-slate-500">Team Netravyuh</span>
                  <a
                    href={member.linkedinUrl}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#0A66C2]/10 hover:bg-[#0A66C2] text-[#0A66C2] hover:text-white text-xs font-semibold transition-colors"
                  >
                    <LinkedInIcon className="w-3.5 h-3.5" />
                    LinkedIn
                  </a>
                </div>
              </article>
            ))}

            {/* Faculty Mentor Card */}
            <article className="bg-slate-900 text-white border border-slate-800 rounded-2xl p-6 flex flex-col justify-between gap-5 shadow-md">
              <div className="space-y-4">
                <div className="flex items-center gap-3.5">
                  <div className="w-12 h-12 rounded-2xl bg-white/10 border border-white/15 text-amber-300 flex items-center justify-center shrink-0">
                    <GraduationCap className="w-6 h-6" />
                  </div>
                  <div>
                    <span className="text-[10px] font-mono uppercase tracking-wider text-amber-300 font-bold">
                      Faculty Mentor
                    </span>
                    <h3 className="text-base font-heading font-bold text-white">
                      Dr. Suresh Raikwar
                    </h3>
                    <p className="text-xs text-slate-300">
                      Professor, CSE • Thapar Institute of Engineering &amp; Technology
                    </p>
                  </div>
                </div>

                <p className="text-xs text-slate-300 leading-relaxed">
                  Guiding Team Netravyuh on research rigor, computer vision benchmarking, and national-security readiness for the SEVA FIRST Innovation Challenge 2026.
                </p>
              </div>

              <div className="pt-3 border-t border-slate-800 flex items-center justify-between text-[11px] font-mono text-slate-400">
                <span>TIET, Patiala</span>
                <a
                  href="https://www.linkedin.com/search/results/people/?keywords=Dr.%20Suresh%20Raikwar%20Thapar%20Institute"
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 text-sky-300 hover:text-white transition-colors"
                >
                  <LinkedInIcon className="w-3.5 h-3.5" />
                  LinkedIn
                </a>
              </div>
            </article>
          </div>
        </div>
      </section>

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
                <div className="p-2.5 rounded-xl bg-[#1D4ED8]/10 text-[#1D4ED8] border border-[#1D4ED8]/20">
                  <ShieldCheck className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="text-base font-bold font-heading text-[#0F172A] uppercase">
                    Command Center Access
                  </h3>
                  <p className="text-xs text-slate-500">
                    {step === 'credentials'
                      ? 'Step 1 of 2: Operator Credentials'
                      : 'Step 2 of 2: 6-Digit OTP Verification'}
                  </p>
                </div>
              </div>

              {step === 'credentials' ? (
                <form onSubmit={handleCredentialsSubmit} className="space-y-4">
                  <div>
                    <label className="block text-xs font-mono font-semibold text-slate-700 mb-1.5">
                      Username
                    </label>
                    <div className="relative">
                      <User className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                      <input
                        type="text"
                        value={username}
                        onChange={(e) => setUsername(e.target.value)}
                        placeholder="operator"
                        required
                        className="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl pl-9 pr-3 py-2 text-xs font-mono text-[#0F172A] focus:outline-none"
                      />
                    </div>
                  </div>

                  <div>
                    <label className="block text-xs font-mono font-semibold text-slate-700 mb-1.5">
                      Password
                    </label>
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

                  <div>
                    <label className="block text-xs font-mono font-semibold text-slate-700 mb-1.5">
                      OTP Delivery Target
                    </label>
                    <div className="relative">
                      <KeyRound className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                      <input
                        type="text"
                        value={contact}
                        onChange={(e) => setContact(e.target.value)}
                        placeholder="operator@drishti.sec"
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
                    className="w-full py-2.5 rounded-xl bg-[#C2410C] hover:bg-[#9A3412] text-white text-xs font-mono font-bold uppercase tracking-wider flex items-center justify-center gap-2 cursor-pointer transition-colors"
                  >
                    Send 6-Digit OTP
                    <ArrowRight className="w-4 h-4" />
                  </button>
                </form>
              ) : (
                <div className="flex flex-col items-center gap-4">
                  <div className="w-full p-3 rounded-xl bg-emerald-50 border border-emerald-200 flex items-start gap-2.5 text-xs">
                    <MailCheck className="w-4 h-4 text-emerald-700 shrink-0 mt-0.5" />
                    <div className="flex-1 min-w-0">
                      <div className="font-semibold text-emerald-900">
                        OTP sent to {contact || 'operator'}
                      </div>
                      <div className="font-mono text-[11px] text-emerald-800 mt-0.5">
                        Dispatched Code:{' '}
                        <strong className="px-1.5 py-0.5 rounded bg-white border border-emerald-300 select-all">
                          {generatedOtp}
                        </strong>
                      </div>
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
                      onClick={issueOtp}
                      className="inline-flex items-center gap-1 text-[#1D4ED8] hover:underline cursor-pointer"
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
    </div>
  );
};
