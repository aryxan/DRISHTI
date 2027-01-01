import { Incident } from '../types/incident';
import { OSINTCard, OSINTContext, OSINTContextByIncident } from '../types/osint';

function isoMinutesAgo(minutesAgo: number, anchorMs: number = Date.now()): string {
  return new Date(anchorMs - minutesAgo * 60_000).toISOString();
}

export function buildDynamicOSINTFromIncident(incident: Incident): OSINTContext {
  const parsedStart = Date.parse(incident.timestamp_start);
  const anchorMs = Number.isFinite(parsedStart) && parsedStart <= Date.now()
    ? parsedStart
    : Date.now();
  const zoneLabel = incident.location_name || incident.zone_id || 'Monitored Sector';
  const primaryCode = (incident.reason_codes[0] || incident.event_type || 'SECURITY_EVENT')
    .replace(/_/g, ' ')
    .toLowerCase();
  const secondaryCode = (incident.reason_codes[1] || 'PERIMETER_WATCH')
    .replace(/_/g, ' ')
    .toLowerCase();

  const cards: OSINTCard[] = [
    {
      card_id: `osint-${incident.incident_id}-feed-1`,
      source_name: 'Regional Operations Advisory Feed',
      category: 'public_records',
      title: `Sector Activity Notice Near ${zoneLabel}`,
      content_snippet: `Automated public advisory index flagged activity matching "${primaryCode}" in proximity to ${zoneLabel} (${incident.camera_id}).`,
      relevance_score: Math.min(96, Math.max(55, incident.threat_score + 6)),
      published_at: isoMinutesAgo(18, anchorMs),
      author_or_handle: 'Civic-Advisory-Sync',
      url: null,
      tags: incident.reason_codes.slice(0, 3).map((c) => c.toLowerCase()),
      verification_status: incident.confidence >= 0.85 ? 'verified' : 'unverified',
    },
    {
      card_id: `osint-${incident.incident_id}-feed-2`,
      source_name: 'Geo-Social Anomaly Monitor',
      category: 'social_media',
      title: `Local Observation Mentioning ${zoneLabel}`,
      content_snippet: `Geo-fenced OSINT stream captured public chatter referencing ${secondaryCode} around ${zoneLabel}.`,
      relevance_score: Math.min(90, Math.max(48, incident.threat_score - 5)),
      published_at: isoMinutesAgo(47, anchorMs),
      author_or_handle: '@GeoWatchStream',
      url: null,
      tags: [incident.camera_id.toLowerCase(), incident.severity.toLowerCase()],
      verification_status: 'unverified',
    },
  ];

  return {
    incident_id: incident.incident_id,
    global_threat_correlation: `${incident.severity.toUpperCase()} CORRELATION: Synthesized ${cards.length} external context signals for ${zoneLabel} (${incident.camera_id}).`,
    cards,
  };
}

export function buildMockOSINTContext(
  incidentId: string,
  incidentHint?: Incident | null
): OSINTContext | null {
  const nowMs = Date.now();

  if (incidentId === 'inc-1042') {
    return {
      incident_id: 'inc-1042',
      global_threat_correlation:
        'HIGH CORRELATION: Recent Telegram threat intel channel mentions targeting municipal substations in Sector 4.',
      cards: [
        {
          card_id: 'osint-card-101',
          source_name: 'Darkweb Threat Monitor #04',
          category: 'threat_intel',
          title: 'Perimeter Power Grid Reconnaissance Chatter',
          content_snippet:
            "Channel 'Infrastruct_Ops' logged discussion referencing sub-station layout in Perimeter Zone 4.",
          relevance_score: 92,
          published_at: isoMinutesAgo(240, nowMs),
          author_or_handle: '@IntelUnit_Alpha',
          url: 'https://darkweb.drishti.internal/intel/101',
          tags: ['substation', 'zone4', 'reconnaissance'],
          verification_status: 'verified',
        },
        {
          card_id: 'osint-card-102',
          source_name: 'Geospatial Social Watch',
          category: 'social_media',
          title: 'Public Report of Unscheduled Maintenance Drone',
          content_snippet:
            "Post report: 'Saw a small quadcopter hovering low near the North perimeter boundary. #SecurityAlert'",
          relevance_score: 78,
          published_at: isoMinutesAgo(30, nowMs),
          author_or_handle: '@LocalObserver_99',
          url: 'https://x.com/LocalObserver_99/status/194829104',
          tags: ['drone', 'perimeter', 'social_feed'],
          verification_status: 'unverified',
        },
        {
          card_id: 'osint-card-103',
          source_name: 'FAA Airspace Registry DB',
          category: 'public_records',
          title: 'No Flight Clearance Granted in Zone 4 Airspace',
          content_snippet:
            'Official Airspace DB check confirms no commercial or civilian drone flight plans approved for Sector 4.',
          relevance_score: 85,
          published_at: isoMinutesAgo(15, nowMs),
          author_or_handle: 'FAA-Registry-Bot',
          url: 'https://faa.gov/airspace/lookup?zone=Z4',
          tags: ['airspace', 'no_fly_zone'],
          verification_status: 'verified',
        },
      ],
    };
  }

  if (incidentId === 'inc-1041') {
    return {
      incident_id: 'inc-1041',
      global_threat_correlation:
        'LOW CORRELATION: License plate matched flagged vehicle list in adjacent precinct.',
      cards: [
        {
          card_id: 'osint-card-201',
          source_name: 'Regional Police ANPR Exchange',
          category: 'public_records',
          title: 'Vehicle Flagged for Expired Registration',
          content_snippet:
            'License plate matching silver sedan reported for missing annual registration check in District 2.',
          relevance_score: 64,
          published_at: isoMinutesAgo(195, nowMs),
          author_or_handle: 'State-ANPR-Feed',
          url: null,
          tags: ['traffic_violation', 'expired_tag'],
          verification_status: 'verified',
        },
      ],
    };
  }

  if (incidentId === 'inc-1040') {
    return {
      incident_id: 'inc-1040',
      global_threat_correlation:
        'MEDIUM CORRELATION: City transit app delayed 3 trains causing surge.',
      cards: [
        {
          card_id: 'osint-card-301',
          source_name: 'Metro Transit Alert API',
          category: 'news',
          title: 'Line B Express Train Delay Announcement',
          content_snippet:
            '3 consecutive train arrivals discharged 1,800 passengers simultaneously at North Gate Plaza terminal.',
          relevance_score: 89,
          published_at: isoMinutesAgo(25, nowMs),
          author_or_handle: '@MetroAlerts',
          url: 'https://metro.local/alerts/train-delay-b',
          tags: ['transit', 'train_delay', 'crowd'],
          verification_status: 'verified',
        },
      ],
    };
  }

  return incidentHint ? buildDynamicOSINTFromIncident(incidentHint) : null;
}

export const mockOSINTContexts: OSINTContextByIncident = {
  'inc-1042': buildMockOSINTContext('inc-1042')!,
  'inc-1041': buildMockOSINTContext('inc-1041')!,
  'inc-1040': buildMockOSINTContext('inc-1040')!,
};
