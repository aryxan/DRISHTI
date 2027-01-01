import { useState, useSyncExternalStore } from 'react';
import { ArrowDown, ArrowUpRight, BellRing, Cctv, ChevronRight, FileSearch, Radio } from 'lucide-react';
import './team-overview.css';

interface TeamMember {
  name: string;
  role: string;
  badge?: string;
  thought: string;
  linkedinUrl: string;
  githubUrl: string;
  portfolioUrl?: string;
}

const TEAM_MEMBERS: TeamMember[] = [
  {
    name: 'Aryan Gupta',
    role: 'Cybersecurity & Implementation Lead',
    badge: 'Team Leader',
    thought:
      '“In national-grade surveillance, a single breached camera can expose the entire network. That is why I architected DRISHTI around zero-trust device authentication, FastAPI RBAC, immutable audit logs, and instant camera quarantine—so even if one node is compromised, the rest of the mission stays protected and operational.”',
    portfolioUrl: 'https://aryangupta2311.me',
    linkedinUrl: 'https://www.linkedin.com/in/aryangupta2311/',
    githubUrl: 'https://github.com/aryxan',
  },
  {
    name: 'Diamond Taneja',
    role: 'Computer Vision & OpenCV',
    thought:
      '“Raw CCTV footage is passive until machines can interpret it in real time. My focus in Computer Vision is building low-latency OpenCV ingestion, multi-object tracking, and anomaly detection pipelines that turn hours of blind multi-camera video into instant, structured security events operators can actually act on.”',
    linkedinUrl: 'https://www.linkedin.com/in/diamond-taneja-472781372/',
    githubUrl: 'https://github.com/tanejadiamond-cpu',
  },
  {
    name: 'Dhairya Gumbhir',
    role: 'AI & open-source intelligence',
    thought:
      '“Alerts without context only overwhelm operators during high-stakes moments. By combining locally hosted Ollama models, RAG, and OSINT fusion with geospatial and public feeds, I ensure DRISHTI explains why an event matters—giving human teams clear, verifiable threat scores in seconds.”',
    linkedinUrl: 'https://www.linkedin.com/in/dhairyagumbhir/',
    githubUrl: 'https://github.com/gumbhirdhairya-rgb',
  },
  {
    name: 'Balgopal Rai Singh',
    role: 'Command Centre interface',
    thought:
      '“During live incidents, every second counts and cluttered screens cost attention. I designed the Command Center to bring live camera telecasts, tactical OpenStreetMap radar, and WebSocket alerts into one calm, responsive workspace so operators can monitor and respond without cognitive overload.”',
    linkedinUrl: 'https://www.linkedin.com/in/balgopal-rai-singh-0b446337a/',
    githubUrl: 'https://github.com/gopal12390',
  },
  {
    name: 'Anish Vaddan',
    role: 'Investigation interface',
    thought:
      '“Detection is only half the battle because verified action requires irrefutable proof. I built the Intelligence & Investigation experience to connect cross-camera entity timelines, SHA-256 evidence integrity, and AI summaries so investigators can trace subjects and reconstruct incidents effortlessly.”',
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

export function TeamOverview({ onLogin }: { onLogin: () => void }) {
  const [choice, setSelected] = useState(0);
  const mobile = useSyncExternalStore(subscribe, () => compact.matches);
  const selected = mobile ? choice : Math.max(0, choice);
  return (
    <>
      <section id="about" className="nt-section" aria-labelledby="nt-about">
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
      <section id="team" className="nt-section" aria-labelledby="nt-team">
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
                  <span aria-hidden>{member.name.split(' ').map(word=>word[0]).join('')}</span>
                  <span><strong>{member.name}</strong><small>{member.role}</small></span>
                  <ChevronRight aria-hidden size={18}/>
                </button>
                <article hidden={selected!==i} id={'profile-'+i} aria-labelledby={'person-'+i}>
                  <h3>{member.name}</h3>
                  <p>{member.badge && member.badge+' · '}{member.role}</p>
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
