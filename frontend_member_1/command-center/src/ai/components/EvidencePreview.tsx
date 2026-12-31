import { useEffect, useState } from 'react';
import { apiService } from '../../services/api';
import { useIntelligence } from '../context/IntelligenceContext';

// Request protected media only while the forensics tab is open.
export function EvidencePreview() {
  const { selectedIncident } = useIntelligence();
  if (!selectedIncident) return null;
  return <EvidencePlayer key={selectedIncident.event_id} eventId={selectedIncident.event_id}
    uri={selectedIncident.evidence_uri} />;
}

function EvidencePlayer({ eventId, uri }: { eventId: string; uri: string }) {
  const [media, setMedia] = useState<{ url: string; image: boolean } | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    if (!eventId || !uri) return;
    const controller = new AbortController();
    let objectUrl: string | undefined;
    void apiService.fetchEventEvidence(eventId, controller.signal).then(result => {
      const url = result.evidence_url;
      if (controller.signal.aborted) {
        if (result.is_blob_url && url) URL.revokeObjectURL(url);
        return;
      }
      if (!result.evidence_available || !url || (!result.is_blob_url && !url.startsWith('https://'))) {
        setError('Evidence unavailable for this event.');
        return;
      }
      if (result.is_blob_url) objectUrl = url;
      setMedia({ url, image: result.mime_type?.startsWith('image/') ?? false });
    }).catch(() => {
      if (!controller.signal.aborted) setError('Unable to retrieve evidence.');
    });
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [eventId, uri]);

  const unavailable = () => setError('This browser could not display the evidence.');
  return (
    <section className="bg-white border border-[#E4E7EC] rounded-xl p-5">
      <h3 className="font-semibold mb-4">Camera evidence</h3>
      {!uri || !eventId ? <p>No evidence attached.</p> :
        error ? <p role="status">{error}</p> :
        !media ? <p role="status">Loading evidence…</p> :
        media.image ? <img src={media.url} alt="Event evidence" referrerPolicy="no-referrer" onError={unavailable} /> :
        <video src={media.url} className="w-full bg-black" controls playsInline preload="metadata" onError={unavailable} />}
    </section>
  );
}
