import { useState, useSyncExternalStore } from 'react';
import { ArrowDown, ArrowUpRight, BellRing, Cctv, ChevronRight, FileSearch, Radio } from 'lucide-react';
import './team-overview.css';

interface TeamMember {
  name: string;
  role: string;
  badge?: string;
  avatarUrl: string;
  thought: string;
  linkedinUrl: string;
  githubUrl: string;
  portfolioUrl?: string;
}

const TEAM_MEMBERS: TeamMember[] = [
  {
    name: 'Aryan Gupta',
    role: 'Cybersecurity, Backend & System Integration',
    badge: 'Team Leader',
    avatarUrl: '/team/aryan.jpg',
    thought:
      '“I led the end-to-end architecture, cybersecurity, and backend integration of DRISHTI—building the core authentication, Security Auditor Portal, complaint tracking, and cross-service deployment so every camera, user session, and evidence clip stays protected.”',
    portfolioUrl: 'https://aryangupta2311.me',
    linkedinUrl: 'https://www.linkedin.com/in/aryangupta2311/',
    githubUrl: 'https://github.com/aryxan',
  },
  {
    name: 'Diamond Taneja',
    role: 'Computer Vision & OpenCV Pipeline',
    avatarUrl: '/team/diamond.jpg',
    thought:
      '“I built the real-time Computer Vision and OpenCV ingestion pipeline—capturing multi-camera tracks, compressing evidence clips, and streaming structured detection events straight into DRISHTI.”',
    linkedinUrl: 'https://www.linkedin.com/in/diamond-taneja-472781372/',
    githubUrl: 'https://github.com/tanejadiamond-cpu',
  },
  {
    name: 'Dhairya Gumbhir',
    role: 'AI/ML Threat Scoring & OSINT Fusion',
    avatarUrl: '/team/dhairya.jpg',
    thought:
      '“I engineered the AI & OSINT intelligence pipeline—combining structured incident reasoning, movement anomaly detection, and calibrated threat-scoring policies so operators receive clear, verifiable risk assessments in seconds.”',
    linkedinUrl: 'https://www.linkedin.com/in/dhairyagumbhir/',
    githubUrl: 'https://github.com/gumbhirdhairya-rgb',
  },
  {
    name: 'Balgopal Rai Singh',
    role: 'Frontend — Command Centre',
    avatarUrl: '/team/balgopal.jpg',
    thought:
      '“I designed and built the Command Centre interface—bringing live camera feeds, interactive tactical maps, real-time alert toasts, and system health telemetry together into a calm, responsive workspace for fast operator decisions.”',
    linkedinUrl: 'https://www.linkedin.com/in/balgopal-rai-singh-0b446337a/',
    githubUrl: 'https://github.com/gopal12390',
  },
  {
    name: 'Anish Vaddan',
    role: 'Frontend — Intelligence & Investigation',
    avatarUrl: '',
    thought:
      '“I built the Intelligence & Investigation portal—connecting AI threat summaries, reason-code tags, OSINT context, and cross-camera timelines with evidence playback so investigators can verify and reconstruct every incident.”',
    linkedinUrl: 'https://www.linkedin.com/in/anish-vaddan-020775387/',
    githubUrl: 'https://github.com/AnishVaddan',
  },
];

const steps = [
  [Cctv, 'Detect', 'Computer vision flags activity in connected camera feeds.'],
  [BellRing, 'Alert', 'Operators see the alert alongside its location and nearby cameras.'],
  [FileSearch, 'Investigate', 'Investigators compare footage across cameras and check the timeline.'],
  [Radio, 'Respond', 'The operator reviews the evidence and decides whether to escalate.'],
] as const;

const compact = matchMedia('(max-width: 900px)');
function subscribe(listener: () => void) {
  compact.addEventListener('change', listener);
  return () => compact.removeEventListener('change', listener);
}

function MemberAvatar({
  member,
  className,
}: {
  member: TeamMember;
  className?: string;
}) {
  const [failed, setFailed] = useState(false);
  const initials = member.name
    .split(' ')
    .map((word) => word[0])
    .join('');

  if (failed || !member.avatarUrl) {
    return (
      <span className={`nt-avatar nt-avatar-fallback ${className ?? ''}`} aria-hidden>
        {initials}
      </span>
    );
  }

  return (
    <img
      src={member.avatarUrl}
      alt={member.name}
      loading="lazy"
      onError={() => setFailed(true)}
      className={`nt-avatar ${className ?? ''}`}
    />
  );
}

export function TeamOverview({ onLogin }: { onLogin: () => void }) {
  const [choice, setSelected] = useState(0);
  const mobile = useSyncExternalStore(subscribe, () => compact.matches);
  const selected = mobile ? choice : Math.max(0, choice);
  return (
    <>
      <section id="about" className="nt-section" aria-labelledby="nt-about" data-scroll-reveal>
        <div className="nt-width nt-intro">
          <div>
            <h2 id="nt-about">About Team Netravyuh</h2>
            <p>We’re five engineers at Thapar Institute of Engineering &amp; Technology in Patiala. We built DRISHTI for the SEVA FIRST Innovation Challenge 2026.</p>
            <p>When an alert comes in, operators need to know what happened before they act. DRISHTI brings the relevant camera views, map locations and video timeline together so they can verify an incident for themselves.</p>
            <a href="#team">Meet our team <ArrowDown size={16}/></a>
          </div>
          <ol aria-label="How DRISHTI works">
            {steps.map(([Icon, title, text], i) => (
              <li key={title}>
                <Icon size={24} strokeWidth={1.7} aria-hidden />
                <div><h3>{title}</h3><p>{text}</p></div>
                <span aria-hidden>0{i+1}</span>
              </li>
            ))}
          </ol>
        </div>
      </section>
      <section id="team" className="nt-section" aria-labelledby="nt-team" data-scroll-reveal>
        <div className="nt-width">
          <div className="nt-heading">
            <h2 id="nt-team">Meet our team</h2>
            <button onClick={onLogin}>Operator login <ArrowUpRight size={16}/></button>
          </div>
          <div className="nt-people">
            {TEAM_MEMBERS.map((member, i) => (
              <div key={member.name} className="nt-entry">
                <button type="button" id={'person-'+i} aria-expanded={selected===i}
                  aria-controls={'profile-'+i} onClick={event => {
                    const button = event.currentTarget;
                    const closing = mobile && selected === i;
                    setSelected(closing ? -1 : i);
                    if (mobile && !closing) {
                      requestAnimationFrame(() => button.scrollIntoView({ block: 'start', behavior: 'instant' }));
                    }
                  }}>
                  <MemberAvatar member={member} />
                  <span><strong>{member.name}</strong><small>{member.role}</small></span>
                  <ChevronRight aria-hidden size={18}/>
                </button>
                <article hidden={selected!==i} id={'profile-'+i} aria-labelledby={'person-'+i}>
                  <div className="nt-profile-head">
                    <MemberAvatar member={member} className="nt-avatar-lg" />
                    <div>
                      <h3>{member.name}</h3>
                      <p>{member.badge && member.badge+' · '}{member.role}</p>
                    </div>
                  </div>
                  <blockquote>{member.thought}</blockquote>
                  <div className="nt-links">
                    {([['LinkedIn',member.linkedinUrl],['GitHub',member.githubUrl],['Portfolio',member.portfolioUrl]] as const)
                      .map(([label,url]) => url && <a key={label} href={url} target="_blank" rel="noreferrer">
                        {label}<ArrowUpRight aria-hidden size={15}/>
                      </a>)}
                  </div>
                </article>
              </div>
            ))}
          </div>
        </div>
      </section>
    </>
  );
}
