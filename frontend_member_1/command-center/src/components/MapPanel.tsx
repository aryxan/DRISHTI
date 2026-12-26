import React, { useState, useEffect, useMemo, useRef } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { HugeiconsIcon } from '@hugeicons/react';
import { Alert02Icon, Camera01Icon } from '@hugeicons/core-free-icons';
import { APP_CONFIG } from '../config/env';
import { useCommandCenter } from '../context/CommandCenterContext';
import { extractGpsCoords } from '../services/api';
import PinCluster, { type ClusterPin } from './reactbits/PinCluster';
import {
  Compass,
  Layers,
  MapPin,
  Maximize2,
  Minimize2,
  Navigation,
  ShieldAlert,
} from 'lucide-react';

interface MapPanelProps {
  isCompactMap?: boolean;
}

export const MapPanel: React.FC<MapPanelProps> = ({ isCompactMap = false }) => {
  const { cameras, incidents, selectedCamera, setSelectedCamera, setSelectedIncident } =
    useCommandCenter();

  const [showZones, setShowZones] = useState(true);
  const [showIncidents, setShowIncidents] = useState(true);
  const [isExpanded, setIsExpanded] = useState(false);

  const mapContainerRef = useRef<HTMLDivElement>(null);
  const mapInstanceRef = useRef<L.Map | null>(null);
  const zonesLayerRef = useRef<L.LayerGroup | null>(null);
  const markersLayerRef = useRef<L.LayerGroup | null>(null);

  const clusterPins: ClusterPin[] = useMemo(
    () =>
      cameras.map((cam) => {
        const activeIncident = incidents.find(
          (i) => i.camera_id === cam.camera_id && i.status !== 'resolved'
        );
        const color = activeIncident
          ? '#f87171'
          : cam.stream_status === 'quarantined'
          ? '#c084fc'
          : cam.stream_status === 'offline' || cam.stream_status === 'degraded'
          ? '#fbbf24'
          : '#34d399';

        const detailText = activeIncident
          ? `${cam.zone_id || cam.location_name} • ALERT${
              activeIncident.threat_score != null ? ` (${activeIncident.threat_score})` : ''
            }`
          : `${cam.zone_id || cam.location_name} • ${cam.stream_status.toUpperCase()}`;

        return {
          id: cam.camera_id,
          title: cam.camera_name,
          detail: detailText,
          color,
          icon: (
            <HugeiconsIcon
              icon={activeIncident ? Alert02Icon : Camera01Icon}
              size={18}
            />
          ),
        };
      }),
    [cameras, incidents]
  );

  const handleClusterSelect = (cameraId: string) => {
    const cam = cameras.find((c) => c.camera_id === cameraId);
    if (!cam) return;
    setSelectedCamera(cam);
    const activeIncident = incidents.find(
      (i) => i.camera_id === cam.camera_id && i.status !== 'resolved'
    );
    if (activeIncident) setSelectedIncident(activeIncident);
  };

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

  // Initialize Leaflet map in full Map View using keyless/env-configured tile template
  useEffect(() => {
    if (isCompactMap || !mapContainerRef.current || mapInstanceRef.current) return;

    const map = L.map(mapContainerRef.current, {
      center: [28.6135, 77.209],
      zoom: 16,
      zoomControl: true,
      attributionControl: false,
    });

    const tileLayer = L.tileLayer(APP_CONFIG.mapTileUrl, {
      attribution: APP_CONFIG.mapTileAttribution,
      maxZoom: 19,
    });

    tileLayer.on('tileerror', () => {
      // Graceful fallback to OpenStreetMap standard tiles if a custom tile provider fails
      if (APP_CONFIG.mapTileUrl !== 'https://tile.openstreetmap.org/{z}/{x}/{y}.png') {
        tileLayer.setUrl('https://tile.openstreetmap.org/{z}/{x}/{y}.png');
      }
    });

    tileLayer.addTo(map);

    zonesLayerRef.current = L.layerGroup().addTo(map);
    markersLayerRef.current = L.layerGroup().addTo(map);

    map.on('click', () => {
      setIsExpanded((prev) => !prev);
    });

    mapInstanceRef.current = map;

    return () => {
      map.remove();
      mapInstanceRef.current = null;
      zonesLayerRef.current = null;
      markersLayerRef.current = null;
    };
  }, [isCompactMap]);

  // Resize Leaflet canvas when expanding or collapsing
  useEffect(() => {
    const map = mapInstanceRef.current;
    if (!map) return;
    const timer = window.setTimeout(() => {
      map.invalidateSize();
    }, 320);
    return () => window.clearTimeout(timer);
  }, [isExpanded]);

  // Render Tactical Sector Zones derived from active cameras/incidents + default entry zone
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

    const colors = ['#1d4ed8', '#ef4444', '#f59e0b', '#10b981'];

    uniqueZones.forEach((zoneName, idx) => {
      const offset = (idx - Math.floor(uniqueZones.length / 2)) * 0.0012;
      const bounds: L.LatLngBoundsExpression = [
        [28.6128 + offset, 77.2078 + offset],
        [28.6142 + offset, 77.2102 + offset],
      ];
      const color = colors[idx % colors.length];
      L.rectangle(bounds, {
        color,
        weight: 1.5,
        dashArray: '5, 5',
        fillColor: color,
        fillOpacity: 0.08,
      })
        .bindTooltip(zoneName, {
          permanent: true,
          direction: 'top',
          className: 'font-mono text-[10px] font-bold',
        })
        .addTo(layer);
    });
  }, [showZones, cameras, incidents]);

  // Render Camera & Incident Markers from live state
  useEffect(() => {
    const layer = markersLayerRef.current;
    if (!layer) return;
    layer.clearLayers();

    cameras.forEach((camera, index) => {
      const activeIncident = incidents.find(
        (i) => i.camera_id === camera.camera_id && i.status !== 'resolved'
      );
      const camCoords = extractGpsCoords(camera as unknown as Record<string, unknown>);
      const incCoords = extractGpsCoords(activeIncident?.metadata);
      const explicitLat = camCoords.latitude ?? incCoords.latitude;
      const explicitLng = camCoords.longitude ?? incCoords.longitude;
      const hasExplicitCoords =
        typeof explicitLat === 'number' &&
        Number.isFinite(explicitLat) &&
        typeof explicitLng === 'number' &&
        Number.isFinite(explicitLng);
      const lat = hasExplicitCoords ? explicitLat : 28.6135 + index * 0.0006;
      const lng = hasExplicitCoords ? explicitLng : 77.209 + index * 0.0006;

      const isSelected = selectedCamera?.camera_id === camera.camera_id;
      const hasAlert = showIncidents && Boolean(activeIncident);

      const statusColor =
        camera.stream_status === 'online'
          ? '#10b981'
          : camera.stream_status === 'degraded'
          ? '#f59e0b'
          : camera.stream_status === 'quarantined'
          ? '#9333ea'
          : '#ef4444';

      const bgColor = isSelected ? '#0f172a' : hasAlert ? '#dc2626' : '#ffffff';
      const textColor = isSelected || hasAlert ? '#ffffff' : '#0f172a';
      const borderColor = isSelected ? '#0f172a' : hasAlert ? '#991b1b' : '#cbd5e1';
      const shortId = camera.camera_id;

      const icon = L.divIcon({
        className: 'drishti-leaflet-marker',
        iconSize: [96, 44],
        iconAnchor: [48, 20],
        html: `
          <div style="display:flex;flex-direction:column;align-items:center;cursor:pointer;">
            <div style="position:relative;width:30px;height:30px;border-radius:9999px;background:${bgColor};color:${textColor};border:2px solid ${borderColor};display:flex;align-items:center;justify-content:center;box-shadow:0 4px 10px rgba(0,0,0,0.18);font-family:monospace;font-size:10px;font-weight:700;">
              ${shortId.slice(0, 3)}
              <span style="position:absolute;bottom:-2px;right:-2px;width:9px;height:9px;border-radius:9999px;background:${statusColor};border:1.5px solid #ffffff;"></span>
            </div>
            <div style="margin-top:2px;padding:1px 5px;background:rgba(255,255,255,0.95);border:1px solid #cbd5e1;border-radius:4px;font-family:monospace;font-size:9px;font-weight:700;color:#0f172a;white-space:nowrap;box-shadow:0 1px 3px rgba(0,0,0,0.1);">
              ${shortId}
            </div>
          </div>
        `,
      });

      const marker = L.marker([lat, lng], { icon }).addTo(layer);

      const incidentLine = activeIncident
        ? `<div style="margin-top:6px;padding-top:6px;border-top:1px solid #fee2e2;color:#b91c1c;font-weight:700;">INCIDENT: ${activeIncident.title}</div>`
        : '';

      marker.bindPopup(
        `<div style="font-family:Inter,sans-serif;font-size:12px;min-width:190px;">
          <div style="font-weight:700;color:#0f172a;">${camera.camera_name}</div>
          <div style="color:#64748b;font-size:11px;margin-top:2px;">${camera.location_name}</div>
          <div style="color:#059669;font-family:monospace;font-size:10px;font-weight:600;margin-top:3px;">${
            hasExplicitCoords
              ? `GPS: ${lat.toFixed(4)}°, ${lng.toFixed(4)}°`
              : `Zone-mapped: ${lat.toFixed(4)}°, ${lng.toFixed(4)}°`
          }</div>
          <div style="margin-top:6px;padding-top:6px;border-top:1px solid #f1f5f9;font-family:monospace;font-size:11px;display:flex;justify-content:space-between;">
            <span>${camera.fps !== null ? `${camera.fps} FPS` : 'N/A FPS'}</span>
            <span style="font-weight:700;">${camera.active_track_count} TRACKS</span>
          </div>
          ${incidentLine}
        </div>`
      );

      marker.on('click', (e) => {
        L.DomEvent.stopPropagation(e);
        setSelectedCamera(camera);
        if (activeIncident) setSelectedIncident(activeIncident);
      });

      if (isSelected) {
        mapInstanceRef.current?.flyTo([lat, lng], 17, { duration: 0.5 });
        marker.openPopup();
      }
    });
  }, [cameras, incidents, selectedCamera, showIncidents, setSelectedCamera, setSelectedIncident]);

  if (isCompactMap) {
    return (
      <div className="relative w-full h-full bg-[#F8FAFC] rounded-2xl overflow-hidden border border-slate-200/90 shadow-[0_10px_30px_-5px_rgba(0,0,0,0.06)] select-none p-4 flex flex-col justify-between">
        <div className="flex items-center justify-between text-xs font-mono text-slate-600">
          <span className="font-bold text-[#0F172A]">LIVE CAMERA POSITIONS</span>
          <span>{cameras.length} NODES</span>
        </div>
        <div className="flex flex-wrap gap-2 mt-3">
          {cameras.map((cam) => {
            const isSelected = selectedCamera?.camera_id === cam.camera_id;
            return (
              <button
                key={cam.camera_id}
                type="button"
                onClick={() => setSelectedCamera(cam)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-mono cursor-pointer transition-colors ${
                  isSelected
                    ? 'bg-[#1D4ED8] text-white border-[#1D4ED8]'
                    : 'bg-white text-slate-800 border-slate-300 hover:bg-slate-50'
                }`}
              >
                <MapPin className="w-3.5 h-3.5" />
                <span>{cam.camera_id}</span>
              </button>
            );
          })}
        </div>
      </div>
    );
  }

  return (
    <>
      {isExpanded && (
        <div
          onClick={() => setIsExpanded(false)}
          className="fixed inset-0 z-40 bg-slate-900/40 backdrop-blur-xs transition-opacity"
        />
      )}
      <div
        className={`flex flex-col bg-white border border-slate-200/90 rounded-2xl overflow-hidden transition-all duration-300 ${
          isExpanded
            ? 'fixed inset-3 md:inset-6 z-50 shadow-2xl'
            : 'h-full relative shadow-[0_10px_30px_-5px_rgba(0,0,0,0.06),0_4px_12px_-2px_rgba(0,0,0,0.04)] hover:shadow-[0_16px_36px_-6px_rgba(0,0,0,0.09),0_6px_16px_-3px_rgba(0,0,0,0.05)]'
        }`}
      >
        {/* Header bar */}
        <div className="px-4 py-3 bg-[#F8FAFC] border-b border-slate-200 flex items-center justify-between gap-2 z-10">
          <div className="flex items-center gap-2">
            <Navigation className="w-4 h-4 text-[#1D4ED8] rotate-45" />
            <h3 className="text-sm font-bold text-[#0F172A] uppercase tracking-wider font-heading">
              Tactical GIS Map (OpenStreetMap)
            </h3>
          </div>

          {/* Layer Toggles & Expand */}
          <div className="flex items-center gap-2 text-xs font-mono">
            <button
              onClick={() => setShowZones(!showZones)}
              className={`flex items-center gap-1.5 px-2.5 py-1 rounded-lg border transition-colors cursor-pointer ${
                showZones
                  ? 'bg-[#1D4ED8] text-white border-[#1D4ED8] shadow-2xs font-semibold'
                  : 'bg-white text-slate-600 border-slate-300 hover:bg-slate-100'
              }`}
            >
              <Layers className="w-3.5 h-3.5" />
              ZONES
            </button>
            <button
              onClick={() => setShowIncidents(!showIncidents)}
              className={`flex items-center gap-1.5 px-2.5 py-1 rounded-lg border transition-colors cursor-pointer ${
                showIncidents
                  ? 'bg-[#C2410C] text-white border-[#C2410C] shadow-2xs font-semibold'
                  : 'bg-white text-slate-600 border-slate-300 hover:bg-slate-100'
              }`}
            >
              <ShieldAlert className="w-3.5 h-3.5" />
              INCIDENTS ({incidents.filter((i) => i.status === 'open').length})
            </button>
            <button
              onClick={() => setIsExpanded(!isExpanded)}
              title={isExpanded ? 'Collapse map (Esc)' : 'Expand map'}
              className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg border bg-[#C2410C] hover:bg-[#9A3412] text-white border-[#C2410C] transition-colors cursor-pointer font-semibold shadow-2xs"
            >
              {isExpanded ? (
                <>
                  <Minimize2 className="w-3.5 h-3.5" />
                  <span className="hidden sm:inline">COLLAPSE</span>
                </>
              ) : (
                <>
                  <Maximize2 className="w-3.5 h-3.5" />
                  <span className="hidden sm:inline">EXPAND</span>
                </>
              )}
            </button>
          </div>
        </div>

        {/* Leaflet Map Container */}
        <div className="relative flex-1 min-h-[360px] bg-slate-100 overflow-hidden">
          <div ref={mapContainerRef} className="w-full h-full z-0" />

          {/* Compass Rose */}
          <div className="absolute top-3 right-3 z-[400] flex items-center gap-1.5 px-2.5 py-1 bg-white/95 border border-slate-200 rounded-lg font-mono text-[10px] text-slate-600 shadow-xs font-medium pointer-events-none">
            <Compass className="w-3.5 h-3.5 text-slate-500" />
            <span>NORTH 000°</span>
          </div>

          {/* Interactive Camera Pin Cluster Overlay */}
          {clusterPins.length > 0 && (
            <div className="hidden md:block absolute bottom-4 left-4 z-[400] w-[280px]">
              <PinCluster
                pins={clusterPins}
                value={selectedCamera?.camera_id}
                onChange={handleClusterSelect}
                surfaceColor="#0f172a"
                inkColor="#f8fafc"
                radius={68}
                pinSize={36}
                ariaLabel="DRISHTI monitored camera nodes"
              />
            </div>
          )}

          {/* Click Hint Badge */}
          <div className="absolute bottom-4 right-3 z-[400] px-2.5 py-1 bg-white/95 border border-slate-200 rounded-lg font-mono text-[10px] text-slate-500 shadow-xs pointer-events-none">
            {isExpanded ? 'Click map or press Esc to collapse' : 'Click map to expand'}
          </div>
        </div>
      </div>
    </>
  );
};
