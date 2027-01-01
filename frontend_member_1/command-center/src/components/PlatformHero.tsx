import { useEffect, useRef, useState } from 'react';
import { ArrowDown, Camera, ChevronLeft, ChevronRight, Pause, Play } from 'lucide-react';
import './hero.css';

const stories = [
  {
    label: 'Overview', image: 'mumbai', alt: 'Mumbai’s Marine Lines waterfront at dusk',
    topic: 'DRISHTI  ·  C4I Surveillance Platform', title: 'From live feeds to verified incidents',
    summary: 'DRISHTI brings camera feeds, alerts and video evidence together so operators can check what happened and coordinate a response.',
    author: 'Dr Vikramjit Kakati', source: 'Marine_Lines_Mumbai_2021.jpg', license: '4.0',
  },
  {
    label: 'Monitoring', image: 'cameras', alt: 'Three surveillance cameras on a rooftop',
    topic: 'Command Centre', title: 'Find the camera closest to an alert',
    summary: 'Locate cameras on the map, check their status and compare nearby views before escalating an incident.',
    author: 'Hustvedt', source: 'Three_Surveillance_cameras.jpg', license: '3.0',
  },
  {
    label: 'Investigation', image: 'monitors', alt: 'A wall of CCTV feeds in a control room',
    topic: 'AI Investigation Portal', title: 'Trace an incident across cameras',
    summary: 'Follow events on a timeline, compare footage and check AI summaries against the original video evidence.',
    author: 'Mark Yeomans', source: 'CCTV_control_room_monitor_wall.jpg', license: '4.0',
  },
  {
    label: 'Security Auditor', image: 'security', alt: 'An aisle between two rows of server cabinets',
    topic: 'Security Auditor Portal', title: 'Review access and sign-in activity',
    summary: 'Check who can access each portal, investigate suspicious sign-ins and trace account changes in the audit log.',
    author: 'Robert.Harker', source: 'Cabinet_Asile.jpg', license: '3.0',
  },
];

export function PlatformHero({ suspended }: { suspended: boolean }) {
  const [index, setIndex] = useState(0);
  const [paused, setPaused] = useState(() => matchMedia('(prefers-reduced-motion: reduce)').matches);
  const [visible, setVisible] = useState(true);
  const start = useRef<number | null>(null);
  const root = useRef<HTMLElement>(null);
  const playing = !paused && !suspended && visible;
  useEffect(() => {
    const observer = new IntersectionObserver(([entry]) => setVisible(entry.isIntersecting));
    observer.observe(root.current!);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    if (!playing) return;
    const timer = window.setInterval(() => {
      if (!document.hidden) setIndex(i => (i + 1) % stories.length);
    }, 9500);
    return () => window.clearInterval(timer);
  }, [playing]);
  function choose(i: number) {
    setPaused(true);
    setIndex((i + stories.length) % stories.length);
  }
  return (
    <section id="home" className="programme" ref={root} aria-label="DRISHTI platform features"
      aria-roledescription="carousel"
      onKeyDown={e => {
        if (e.key === 'ArrowLeft') choose(index - 1);
        if (e.key === 'ArrowRight') choose(index + 1);
      }}
      onTouchStart={e => { start.current = e.touches[0].clientX; }}
      onTouchEnd={e => {
        const dx = e.changedTouches[0].clientX - (start.current ?? e.changedTouches[0].clientX);
        if (Math.abs(dx) > 60) choose(index + (dx < 0 ? 1 : -1));
        start.current = null;
      }}>

      <div className="campaign" aria-live={playing ? 'off' : 'polite'}>
        {stories.map((story,i) => (
          <article key={story.image} aria-hidden={index !== i} inert={index !== i}>
            <img src={'/field/'+story.image+'.webp'} alt={story.alt} fetchPriority={i===0?'high':'low'} />
            <div className="field-copy">
              <p>{story.topic}</p>
              <h1>{story.title}</h1>
              <p>{story.summary}</p>
              <a href="#about" onFocus={()=>setPaused(true)}>About the project <ArrowDown size={16}/></a>
            </div>
            <div className="field-credit" onFocus={()=>setPaused(true)}>
              <Camera size={14}/>
              <a href={'https://commons.wikimedia.org/wiki/File:'+story.source} target="_blank" rel="noreferrer">{story.author}</a>
              <a href={'https://creativecommons.org/licenses/by-sa/'+story.license+'/'} target="_blank" rel="noreferrer">CC BY-SA {story.license}</a>
              <span>· Cropped</span>
            </div>
          </article>
        ))}
      </div>
      <div className="field-rail">
        <div className="field-tabs">
          {stories.map((item,i)=>
            <button key={item.image} type="button" aria-pressed={i===index} onClick={()=>choose(i)}>
              <span>0{i+1}</span>{item.label}
            </button>)}
        </div>
        <div className="field-actions">
          <button type="button" aria-label="Previous slide" onClick={()=>choose(index-1)}><ChevronLeft/></button>
          <button type="button" aria-label={paused?'Play slideshow':'Pause slideshow'}
            onClick={()=>setPaused(value=>!value)}>{paused?<Play/>:<Pause/>}</button>
          <button type="button" aria-label="Next slide" onClick={()=>choose(index+1)}><ChevronRight/></button>
        </div>
      </div>
    </section>
  );
}
