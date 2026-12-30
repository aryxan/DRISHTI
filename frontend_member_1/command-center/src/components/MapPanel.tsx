import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { APP_CONFIG } from '../config/env';
import { useCommandCenter } from '../context/CommandCenterContext';
import { extractGpsCoords } from '../services/api';
import { matchesCameraQuery } from '../types/camera';
import type { IncidentSeverity } from '../types/incident';
import {
  formatReadableEventTitle,
  IncidentStatusBadge,
  SeverityBadge,
} from './ui/CommandPrimitives';
import {
  Crosshair,
  Layers,
  MapPin,
  Maximize2,
  Minimize2,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  ShieldAlert,
  Video,
  X,
} from 'lucide-react';

interface MapPanelProps {
  isCompactMap?: boolean;
}

const DEFAULT_CENTER: [number, number] = [28.6135, 77.209];
const DEFAULT_ZOOM = 16;

export const MapPanel: React.FC<MapPanelProps> = ({ isCompactMap = false }) => {
  const { cameras, incidents, selectedCamera, setSelectedCamera, setSelectedIncident } =
    useCommandCenter();

  const [showCameras, setShowCameras] = useState(true);
  const [showZones, setShowZones] = useState(true);
  const [showIncidents, setShowIncidents] = useState(true);
  const [severityFilter, setSeverityFilter] = useState<IncidentSeverity | 'ALL'>('ALL');
  const [searchQuery, setSearchQuery] = useState('');
  const [panelOpen, setPanelOpen] = useState(true);
  const [isExpanded, setIsExpanded] = useState(false);

  const mapContainerRef = useRef<HTMLDivElement>(null);
  const mapInstanceRef = useRef<L.Map | null>(null);
  const zonesLayerRef = useRef<L.LayerGroup | null>(null);
  const markersLayerRef = useRef<L.LayerGroup | null>(null);
  const markerByIdRef = useRef<Map<string, L.Marker>>(new Map());

  const filteredCameras = useMemo(() => {
    if (!searchQuery.trim()) return cameras;
    return cameras.filter((c) => matchesCameraQuery(c, searchQuery));
  }, [cameras, searchQuery]);

  const activeIncidents = useMemo(() => {
    return incidents.filter((i) => {
      if (i.status === 'resolved') return false;
      if (severityFilter !== 'ALL' && i.severity !== severityFilter) return false;
      return true;
    });
  }, [incidents, severityFilter]);

  useEffect(() => {
    if (!isExpanded) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setIsExpanded(false);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isExpanded]);

  // Initialize Leaflet map once; never recreate on data updates
  useEffect(() => {
    if (isCompactMap || !mapContainerRef.current || mapInstanceRef.current) return;

    const map = L.map(mapContainerRef.current, {
      center: DEFAULT_CENTER,
      zoom: DEFAULT_ZOOM,
      zoomControl: true,
      attributionControl: true,
    });

    const tileLayer = L.tileLayer(APP_CONFIG.mapTileUrl, {
      attribution: APP_CONFIG.mapTileAttribution,
      maxZoom: 19,
    });

    tileLayer.on('tileerror', () => {
      if (APP_CONFIG.mapTileUrl !== 'https://tile.openstreetmap.org/{z}/{x}/{y}.png') {
        tileLayer.setUrl('https://tile.openstreetmap.org/{z}/{x}/{y}.png');
      }
    });

    tileLayer.addTo(map);

    zonesLayerRef.current = L.layerGroup().addTo(map);
    markersLayerRef.current = L.layerGroup().addTo(map);
    mapInstanceRef.current = map;

    return () => {
      map.remove();
      mapInstanceRef.current = null;
      zonesLayerRef.current = null;
      markersLayerRef.current = null;
      markerByIdRef.current.clear();
    };
  }, [isCompactMap]);

  useEffect(() => {
    const map = mapInstanceRef.current;
    if (!map) return;
    const timer = window.setTimeout(() => {
      map.invalidateSize();
    }, 220);
    return () => window.clearTimeout(timer);
  }, [isExpanded, panelOpen]);

  // Render monitoring zones
  useEffect(() => {
    const layer = zonesLayerRef.current;
    if (!layer) return;
    layer.clearLayers();
    if (!showZones) return;

    const uniqueZones = Array.from(
      new Set(
        [
          ...cameras.map((c) => c.zone_id || c.location_name),
          ...incidents.map((i) => i.zone_id || i.location_name),
        ].filter(Boolean)
      )
    );

    const colors = ['#175CD3', '#067647', '#B54708', '#B42318'];

    uniqueZones.forEach((zoneName, idx) => {
      const offset = (idx - Math.floor(uniqueZones.length / 2)) * 0.0012;
      const bounds: L.LatLngBoundsExpression = [
        [DEFAULT_CENTER[0] - 0.0007 + offset, DEFAULT_CENTER[1] - 0.0012 + offset],
        [DEFAULT_CENTER[0] + 0.0007 + offset, DEFAULT_CENTER[1] + 0.0012 + offset],
      ];
      const color = colors[idx % colors.length];
      L.rectangle(bounds, {
        color,
        weight: 1.5,
        dashArray: '5, 5',
        fillColor: color,
        fillOpacity: 0.07,
      })
        .bindTooltip(zoneName, {
          direction: 'center',
          className: 'text-[11px] font-medium',
        })
        .addTo(layer);
    });
  }, [showZones, cameras, incidents]);

  // Update markers cleanly without resetting user's zoom or pan
  useEffect(() => {
    const layer = markersLayerRef.current;
    if (!layer) return;
    layer.clearLayers();
    markerByIdRef.current.clear();

    if (!showCameras) return;

    filteredCameras.forEach((camera, index) => {
      const activeIncident = activeIncidents.find((i) => i.camera_id === camera.camera_id);
      const camCoords = extractGpsCoords(camera as unknown as Record<string, unknown>);
      const incCoords = extractGpsCoords(activeIncident?.metadata);
      const explicitLat = camCoords.latitude ?? incCoords.latitude;
      const explicitLng = camCoords.longitude ?? incCoords.longitude;
      const hasExplicitCoords =
        typeof explicitLat === 'number' &&
        Number.isFinite(explicitLat) &&
        typeof explicitLng === 'number' &&
        Number.isFinite(explicitLng);

      const lat = hasExplicitCoords ? explicitLat : DEFAULT_CENTER[0] + index * 0.0006;
      const lng = hasExplicitCoords ? explicitLng : DEFAULT_CENTER[1] + index * 0.0006;

      const isSelected = selectedCamera?.camera_id === camera.camera_id;
      const hasAlert = showIncidents && Boolean(activeIncident);

      const statusColor =
        camera.stream_status === 'online'
          ? '#067647'
          : camera.stream_status === 'degraded'
          ? '#B54708'
          : camera.stream_status === 'quarantined'
          ? '#5925DC'
          : '#B42318';

      const bgColor = isSelected ? '#175CD3' : hasAlert ? '#B42318' : '#FFFFFF';
      const textColor = isSelected || hasAlert ? '#FFFFFF' : '#101828';
      const borderColor = isSelected ? '#175CD3' : hasAlert ? '#B42318' : '#D0D5DD';

      const icon = L.divIcon({
        className: 'drishti-leaflet-marker',
        iconSize: [110, 44],
        iconAnchor: [55, 20],
        html: `
          <div style="display:flex;flex-direction:column;align-items:center;cursor:pointer;">
            <div style="position:relative;width:30px;height:30px;border-radius:9999px;background:${bgColor};color:${textColor};border:2px solid ${borderColor};display:flex;align-items:center;justify-content:center;box-shadow:0 2px 8px rgba(16,24,40,0.18);font-family:Inter,sans-serif;font-size:10px;font-weight:600;">
              ${camera.camera_id.slice(0, 3)}
              <span style="position:absolute;bottom:-2px;right:-2px;width:9px;height:9px;border-radius:9999px;background:${statusColor};border:1.5px solid #ffffff;"></span>
            </div>
            <div style="margin-top:2px;padding:1px 6px;background:rgba(255,255,255,0.95);border:1px solid #E4E7EC;border-radius:4px;font-family:Inter,sans-serif;font-size:10px;font-weight:500;color:#101828;white-space:nowrap;box-shadow:0 1px 2px rgba(16,24,40,0.08);">
              ${camera.camera_name}
            </div>
          </div>
        `,
      });

      const marker = L.marker([lat, lng], { icon }).addTo(layer);
      markerByIdRef.current.set(camera.camera_id, marker);

      marker.on('click', (e) => {
        L.DomEvent.stopPropagation(e);
        setSelectedCamera(camera);
        if (activeIncident) setSelectedIncident(activeIncident);
      });
    });
  }, [
    filteredCameras,
    activeIncidents,
    selectedCamera,
    showCameras,
    showIncidents,
    setSelectedCamera,
    setSelectedIncident,
  ]);

  const handleFocusCamera = useCallback(
    (cameraId: string) => {
      const cam = cameras.find((c) => c.camera_id === cameraId);
      if (!cam) return;
      setSelectedCamera(cam);
      const marker = markerByIdRef.current.get(cameraId);
      if (marker && mapInstanceRef.current) {
        mapInstanceRef.current.flyTo(marker.getLatLng(), Math.max(mapInstanceRef.current.getZoom(), 17), {
          duration: 0.45,
        });
      }
    },
    [cameras, setSelectedCamera]
  );

  const handleRecenter = () => {
    const map = mapInstanceRef.current;
    if (!map) return;
    const markers = Array.from(markerByIdRef.current.values());
    if (markers.length > 0) {
      const group = L.featureGroup(markers);
      map.fitBounds(group.getBounds().pad(0.25), { maxZoom: 17 });
    } else {
      map.setView(DEFAULT_CENTER, DEFAULT_ZOOM);
    }
  };

  if (isCompactMap) {
    return (
      <div className="w-full bg-white rounded-[12px] border border-[#E4E7EC] p-4 flex flex-col gap-3">
        <div className="flex items-center justify-between text-[13px]">
          <span className="font-semibold text-[#101828]">Camera locations</span>
          <span className="text-[#667085] sa-tabular">{cameras.length} nodes</span>
        </div>
        <div className="flex flex-wrap gap-2">
          {cameras.map((cam) => {
            const isSelected = selectedCamera?.camera_id === cam.camera_id;
            return (
              <button
                key={cam.camera_id}
                type="button"
                onClick={() => setSelectedCamera(cam)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-[8px] border text-[12px] font-medium cursor-pointer transition-colors ${
                  isSelected
                    ? 'bg-[#175CD3] text-white border-[#175CD3]'
                    : 'bg-white text-[#344054] border-[#E4E7EC] hover:bg-[#F7F9FC]'
                }`}
              >
                <MapPin className="w-3.5 h-3.5" />
                <span>{cam.camera_name}</span>
              </button>
            );
          })}
        </div>
      </div>
    );
  }

  const selectedIncidentForCam = selectedCamera
    ? activeIncidents.find((i) => i.camera_id === selectedCamera.camera_id) || null
    : null;

  return (
    <>
      {isExpanded && (
        <div
          onClick={() => setIsExpanded(false)}
          className="fixed inset-0 z-40 bg-[#101828]/40 backdrop-blur-[2px]"
        />
      )}

      <div
        className={`flex flex-col bg-white border border-[#E4E7EC] rounded-[12px] overflow-hidden ${
          isExpanded ? 'fixed inset-3 md:inset-6 z-50 shadow-2xl' : 'h-full relative'
        }`}
      >
        {/* Map Header Toolbar */}
        <div className="px-4 py-3 bg-white border-b border-[#E4E7EC] flex flex-wrap items-center justify-between gap-3 z-10">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setPanelOpen((v) => !v)}
              aria-label={panelOpen ? 'Hide map sidebar' : 'Show map sidebar'}
              className="h-8 w-8 inline-flex items-center justify-center rounded-[6px] border border-[#E4E7EC] bg-white hover:bg-[#F7F9FC] text-[#475467] cursor-pointer"
            >
              {panelOpen ? (
                <PanelLeftClose className="w-4 h-4" />
              ) : (
                <PanelLeftOpen className="w-4 h-4" />
              )}
            </button>
            <div>
              <h1 className="text-[16px] font-semibold text-[#101828]">Operational map</h1>
              <p className="text-[12px] text-[#667085]">
                {filteredCameras.length} cameras · {activeIncidents.length} active{' '}
                {activeIncidents.length === 1 ? 'incident' : 'incidents'}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={handleRecenter}
              className="h-8 px-3 inline-flex items-center gap-1.5 rounded-[6px] border border-[#E4E7EC] bg-white hover:bg-[#F7F9FC] text-[12px] font-medium text-[#344054] cursor-pointer"
            >
              <Crosshair className="w-3.5 h-3.5" />
              Re-centre
            </button>

            <button
              type="button"
              onClick={() => setIsExpanded((v) => !v)}
              className="h-8 px-3 inline-flex items-center gap-1.5 rounded-[6px] bg-[#175CD3] hover:bg-[#1849A9] text-white text-[12px] font-medium cursor-pointer"
            >
              {isExpanded ? (
                <>
                  <Minimize2 className="w-3.5 h-3.5" />
                  <span>Exit fullscreen</span>
                </>
              ) : (
                <>
                  <Maximize2 className="w-3.5 h-3.5" />
                  <span>Fullscreen</span>
                </>
              )}
            </button>
          </div>
        </div>

        {/* Workspace Body */}
        <div className="flex-1 flex min-h-0 relative">
          {/* Collapsible Side Panel */}
          {panelOpen && (
            <aside className="w-72 sm:w-80 border-r border-[#E4E7EC] bg-white flex flex-col shrink-0 z-10 overflow-y-auto">
              {/* Search */}
              <div className="p-3.5 border-b border-[#E4E7EC] space-y-3">
                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-[#667085] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Search camera or zone…"
                    className="w-full h-8 bg-[#F9FAFB] border border-[#D0D5DD] focus:border-[#175CD3] focus:bg-white rounded-[6px] pl-8 pr-7 text-[12px] text-[#101828] focus:outline-none"
                  />
                  {searchQuery && (
                    <button
                      type="button"
                      onClick={() => setSearchQuery('')}
                      aria-label="Clear map search"
                      className="absolute right-2 top-1/2 -translate-y-1/2 text-[#667085] hover:text-[#101828] cursor-pointer"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>

                {/* Layer Toggles */}
                <div className="space-y-1.5">
                  <div className="text-[11px] font-medium text-[#667085] flex items-center gap-1.5">
                    <Layers className="w-3.5 h-3.5" />
                    Map layers
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    <button
                      type="button"
                      onClick={() => setShowCameras((v) => !v)}
                      className={`px-2.5 py-1 rounded-[6px] border text-[11px] font-medium cursor-pointer ${
                        showCameras
                          ? 'bg-[#EFF6FF] border-[#B2DDFF] text-[#175CD3]'
                          : 'bg-white border-[#E4E7EC] text-[#475467]'
                      }`}
                    >
                      Cameras
                    </button>
                    <button
                      type="button"
                      onClick={() => setShowZones((v) => !v)}
                      className={`px-2.5 py-1 rounded-[6px] border text-[11px] font-medium cursor-pointer ${
                        showZones
                          ? 'bg-[#EFF6FF] border-[#B2DDFF] text-[#175CD3]'
                          : 'bg-white border-[#E4E7EC] text-[#475467]'
                      }`}
                    >
                      Zones
                    </button>
                    <button
                      type="button"
                      onClick={() => setShowIncidents((v) => !v)}
                      className={`px-2.5 py-1 rounded-[6px] border text-[11px] font-medium cursor-pointer ${
                        showIncidents
                          ? 'bg-[#FEF3F2] border-[#FECDCA] text-[#B42318]'
                          : 'bg-white border-[#E4E7EC] text-[#475467]'
                      }`}
                    >
                      Incidents
                    </button>
                  </div>
                </div>

                {/* Severity Filter */}
                <div>
                  <label className="block text-[11px] font-medium text-[#667085] mb-1">
                    Incident severity filter
                  </label>
                  <select
                    value={severityFilter}
                    onChange={(e) => setSeverityFilter(e.target.value as IncidentSeverity | 'ALL')}
                    className="w-full h-8 px-2.5 rounded-[6px] border border-[#D0D5DD] bg-white text-[12px] text-[#344054]"
                  >
                    <option value="ALL">All severities</option>
                    <option value="critical">Critical</option>
                    <option value="high">High</option>
                    <option value="medium">Medium</option>
                    <option value="low">Low</option>
                  </select>
                </div>
              </div>

              {/* Camera List */}
              <div className="flex-1 overflow-y-auto divide-y divide-[#E4E7EC]">
                {filteredCameras.length === 0 ? (
                  <div className="p-6 text-center text-[12px] text-[#667085]">
                    No matching cameras on map.
                  </div>
                ) : (
                  filteredCameras.map((cam) => {
                    const isSelected = selectedCamera?.camera_id === cam.camera_id;
                    const inc = activeIncidents.find((i) => i.camera_id === cam.camera_id);
                    return (
                      <button
                        key={cam.camera_id}
                        type="button"
                        onClick={() => handleFocusCamera(cam.camera_id)}
                        className={`w-full text-left px-3.5 py-3 transition-colors cursor-pointer ${
                          isSelected ? 'bg-[#EFF6FF]/70' : 'hover:bg-[#F7F9FC]'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-[13px] font-medium text-[#101828] truncate">
                            {cam.camera_name}
                          </span>
                          {inc && (
                            <ShieldAlert className="w-3.5 h-3.5 text-[#B42318] shrink-0" />
                          )}
                        </div>
                        <div className="text-[11px] text-[#667085] mt-0.5 truncate">
                          <span className="font-mono">{cam.camera_id}</span> ·{' '}
                          {cam.zone_id || cam.location_name}
                        </div>
                      </button>
                    );
                  })
                )}
              </div>
            </aside>
          )}

          {/* Leaflet Canvas */}
          <div className="relative flex-1 bg-[#F7F9FC] overflow-hidden">
            <div ref={mapContainerRef} className="w-full h-full z-0" />

            {/* Contextual Details Card for Selected Camera */}
            {selectedCamera && (
              <div className="absolute bottom-4 right-4 z-[400] w-80 max-w-[calc(100%-2rem)] bg-white border border-[#E4E7EC] rounded-[12px] shadow-xl p-4 text-[#101828]">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <div className="w-8 h-8 rounded-[8px] bg-[#EFF6FF] text-[#175CD3] flex items-center justify-center shrink-0">
                      <Video className="w-4 h-4" />
                    </div>
                    <div className="min-w-0">
                      <h4 className="text-[14px] font-semibold truncate">
                        {selectedCamera.camera_name}
                      </h4>
                      <p className="text-[12px] text-[#667085] truncate">
                        {selectedCamera.location_name}
                      </p>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => setSelectedCamera(null)}
                    aria-label="Close camera details"
                    className="p-1 rounded-[6px] text-[#667085] hover:text-[#101828] hover:bg-[#F7F9FC] cursor-pointer"
                  >
                    <X className="w-4 h-4" />
                  </button>
                </div>

                <div className="mt-3 pt-3 border-t border-[#E4E7EC] flex items-center justify-between text-[12px] text-[#475467] sa-tabular">
                  <span className="capitalize">Status: {selectedCamera.stream_status}</span>
                  <span>
                    {selectedCamera.fps !== null ? `${selectedCamera.fps.toFixed(1)} FPS` : 'FPS unavailable'}
                  </span>
                </div>

                {selectedIncidentForCam && (
                  <div className="mt-3 p-2.5 rounded-[8px] bg-[#FEF3F2] border border-[#FECDCA] space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <SeverityBadge severity={selectedIncidentForCam.severity} />
                      <IncidentStatusBadge status={selectedIncidentForCam.status} />
                    </div>
                    <div className="text-[12px] font-medium text-[#101828]">
                      {formatReadableEventTitle(
                        selectedIncidentForCam.title || selectedIncidentForCam.event_type
                      )}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </>
  );
};
