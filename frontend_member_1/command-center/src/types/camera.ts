export type StreamStatus = 'online' | 'offline' | 'degraded' | 'quarantined';

/** Exact PostgreSQL/Neon `camera_quarantines` table contract */
export interface CameraQuarantineRecord {
  id: string;
  camera_id: string;
  reason: string;
  quarantined_by: string;
  status: string;
  created_at: string;
}

export interface CameraCardData {
  camera_id: string;
  camera_name: string;
  location_name: string;
  zone_id?: string;
  stream_status: StreamStatus;
  fps: number | null;
  resolution_width: number | null;
  resolution_height: number | null;
  active_track_count: number;
  latest_event_type: string;
  latest_event_time: string | null;
  last_frame_at?: string | null;
  frame_error?: string | null;
  latest_event_id?: string | null;
  latest_evidence_sha256?: string | null;
  thumbnail_url: string;
  stream_url: string;
  is_edge_node?: boolean;
  edge_node_url?: string;
  is_quarantined?: boolean;
  quarantine_record?: CameraQuarantineRecord | null;
  // Spatial coordinates for MapPanel integration
  latitude?: number;
  longitude?: number;
  gps_lat?: number;
  gps_lon?: number;
}

export function matchesCameraQuery(cam: CameraCardData, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  return (
    cam.camera_id.toLowerCase().includes(q) ||
    cam.camera_name.toLowerCase().includes(q) ||
    cam.location_name.toLowerCase().includes(q) ||
    (cam.zone_id?.toLowerCase().includes(q) ?? false) ||
    cam.stream_status.toLowerCase().includes(q) ||
    cam.latest_event_type.toLowerCase().includes(q)
  );
}
