import React, { useState, useEffect, useRef } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { useCommandCenter } from '../context/CommandCenterContext';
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

  // Initialize Leaflet map in full Map View
  useEffect(() => {
    if (isCompactMap || !mapContainerRef.current || mapInstanceRef.current) return;

    const map = L.map(mapContainerRef.current, {
      center: [28.6135, 77.2090],
      zoom: 16,
      zoomControl: true,
    });

    L.tileLayer('https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png', {
      attribution: '&copy; OpenStreetMap contributors &copy; CARTO',
      maxZoom: 19,
    }).addTo(map);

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

  // Render Tactical Sector Zones
  useEffect(() => {
    const layer = zonesLayerRef.current;
    if (!layer) return;
    layer.clearLayers();

    if (!showZones) return;

    const tacticalZones: Array<{
      name: string;
      bounds: L.LatLngBoundsExpression;
      color: string;
    }> = [
      {
        name: 'ZONE ALPHA (NORTH PERIMETER)',
        bounds: [
          [28.6136, 77.2072],
          [28.6156, 77.2102],
        ],
        color: '#ef4444',
      },
      {
        name: 'ZONE BRAVO (SERVER VAULT)',
        bounds: [
          [28.6126, 77.2096],
          [28.6142, 77.2118],
        ],
        color: '#f59e0b',
      },
      {
        name: 'ZONE CHARLIE (MAIN GATE / ACCESS)',
        bounds: [
          [28.6112, 77.2068],
          [28.6130, 77.2094],
        ],
        color: '#3b82f6',
      },
      {
        name: 'ZONE DELTA (LOGISTICS YARD)',
        bounds: [
          [28.6118, 77.2050],
          [28.6135, 77.2070],
        ],
        color: '#10b981',
      },
    ];

    tacticalZones.forEach((zone) => {
      L.rectangle(zone.bounds, {
        color: zone.color,
        weight: 1.5,
        dashArray: '5, 5',
        fillColor: zone.color,
        fillOpacity: 0.08,
      })
        .bindTooltip(zone.name, {
          permanent: true,
          direction: 'top',
          className: 'font-mono text-[10px] font-bold',
        })
        .addTo(layer);
    });
  }, [showZones]);

  // Render Camera & Incident Markers
  useEffect(() => {
    const layer = markersLayerRef.current;
    if (!layer) return;
    layer.clearLayers();

    cameras.forEach((camera, index) => {
      const lat = camera.latitude ?? 28.6135 + (index - 2) * 0.0008;
      const lng = camera.longitude ?? 77.2090 + (index - 2) * 0.0008;

      const activeIncident = incidents.find(
        (i) => i.camera_id === camera.camera_id && i.status !== 'resolved'
      );
      const isSelected = selectedCamera?.camera_id === camera.camera_id;
      const hasAlert = showIncidents && Boolean(activeIncident);

      const statusColor =
        camera.stream_status === 'online'
          ? '#10b981'
          : camera.stream_status === 'degraded'
          ? '#f59e0b'
          : '#ef4444';

      const bgColor = isSelected ? '#0f172a' : hasAlert ? '#dc2626' : '#ffffff';
      const textColor = isSelected || hasAlert ? '#ffffff' : '#0f172a';
      const borderColor = isSelected ? '#0f172a' : hasAlert ? '#991b1b' : '#cbd5e1';
      const shortId = camera.camera_id.startsWith('CAM-')
        ? camera.camera_id
        : camera.camera_id.split('-')[0].toUpperCase();

      const icon = L.divIcon({
        className: 'drishti-leaflet-marker',
        iconSize: [70, 44],
        iconAnchor: [35, 20],
        html: `
          <div style="display:flex;flex-direction:column;align-items:center;cursor:pointer;">
            <div style="position:relative;width:30px;height:30px;border-radius:9999px;background:${bgColor};color:${textColor};border:2px solid ${borderColor};display:flex;align-items:center;justify-content:center;box-shadow:0 4px 10px rgba(0,0,0,0.18);font-family:monospace;font-size:10px;font-weight:700;">
              ${shortId.replace('CAM-', 'C')}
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
          <div style="color:#059669;font-family:monospace;font-size:10px;font-weight:600;margin-top:3px;">GPS: ${lat.toFixed(4)}°, ${lng.toFixed(4)}°</div>
          <div style="margin-top:6px;padding-top:6px;border-top:1px solid #f1f5f9;font-family:monospace;font-size:11px;display:flex;justify-content:space-between;">
            <span>${camera.fps} FPS</span>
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

  const compactPins = [
    { id: 'CAM-01', label: 'CAM-01', color: 'bg-slate-800 text-white', x: 38, y: 38 },
    { id: 'CAM-02', label: 'CAM-02', color: 'bg-slate-700 text-white', x: 82, y: 32 },
    { id: 'CAM-03', label: 'CAM-03', color: 'bg-slate-800 text-white', x: 55, y: 68 },
    { id: 'CAM-04', label: 'CAM-04', color: 'bg-slate-900 text-white', x: 85, y: 72 },
  ];

  if (isCompactMap) {
    return (
      <div className="relative w-full h-full bg-[#F8FAFC] rounded-2xl overflow-hidden border border-slate-200/90 shadow-[0_10px_30px_-5px_rgba(0,0,0,0.06),0_4px_12px_-2px_rgba(0,0,0,0.04)] hover:shadow-[0_16px_36px_-6px_rgba(0,0,0,0.09),0_6px_16px_-3px_rgba(0,0,0,0.05)] transition-all duration-300 select-none">
        <svg
          className="absolute inset-0 w-full h-full object-cover pointer-events-none"
          viewBox="0 0 500 400"
          preserveAspectRatio="none"
        >
          <rect width="500" height="400" fill="#FAFAFA" />
          <rect x="20" y="30" width="110" height="90" rx="8" fill="#F0F0F2" />
          <rect x="180" y="240" width="90" height="120" rx="6" fill="#F0F0F2" />
          <rect x="340" y="40" width="130" height="80" rx="8" fill="#F0F0F2" />
          <rect x="30" y="280" width="80" height="80" rx="6" fill="#F0F0F2" />
          <path
            d="M 380,0 Q 360,120 400,200 T 420,400 L 460,400 Q 440,240 430,120 T 450,0 Z"
            fill="#E2E8F0"
            opacity="0.9"
          />
          <rect x="160" y="50" width="70" height="60" fill="#EAEAEA" />
          <rect x="250" y="70" width="60" height="50" fill="#EAEAEA" />
          <rect x="150" y="140" width="80" height="70" fill="#EAEAEA" />
          <rect x="250" y="150" width="70" height="60" fill="#EAEAEA" />
          <rect x="300" y="250" width="80" height="90" fill="#EAEAEA" />
          <line x1="0" y1="90" x2="500" y2="90" stroke="#FFFFFF" strokeWidth="6" />
          <line x1="0" y1="180" x2="500" y2="180" stroke="#FFFFFF" strokeWidth="8" />
          <line x1="0" y1="270" x2="500" y2="270" stroke="#FFFFFF" strokeWidth="7" />
          <line x1="140" y1="0" x2="140" y2="400" stroke="#FFFFFF" strokeWidth="7" />
          <line x1="240" y1="0" x2="240" y2="400" stroke="#FFFFFF" strokeWidth="8" />
          <line x1="330" y1="0" x2="330" y2="400" stroke="#FFFFFF" strokeWidth="7" />
          <line x1="0" y1="360" x2="480" y2="20" stroke="#E4E4E7" strokeWidth="10" />
          <line x1="0" y1="360" x2="480" y2="20" stroke="#FFFFFF" strokeWidth="6" />
        </svg>

        {compactPins.map((pin) => {
          const matchedCam = cameras.find((c) => c.camera_id === pin.id);
          const isSelected = selectedCamera?.camera_id === pin.id;
          return (
            <div
              key={pin.id}
              onClick={() => matchedCam && setSelectedCamera(matchedCam)}
              className="absolute -translate-x-1/2 -translate-y-1/2 cursor-pointer z-20 group transition-transform hover:scale-110"
              style={{ left: `${pin.x}%`, top: `${pin.y}%` }}
            >
              <div className="flex flex-col items-center">
                <div
                  className={`w-7 h-7 rounded-full flex items-center justify-center shadow-md border-2 border-white transition-all ${
                    pin.color
                  } ${isSelected ? 'ring-2 ring-white scale-110' : ''}`}
                >
                  <MapPin className="w-4 h-4 fill-current" />
                </div>
                <div className="mt-1 px-1.5 py-0.5 bg-white border border-zinc-400 rounded shadow-xs text-[10px] font-mono font-bold text-black">
                  {pin.label}
                </div>
              </div>
            </div>
          );
        })}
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
              Tactical GIS Map (Leaflet)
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

          {/* Click Hint Badge */}
          <div className="absolute bottom-6 left-3 z-[400] px-2.5 py-1 bg-white/95 border border-slate-200 rounded-lg font-mono text-[10px] text-slate-500 shadow-xs pointer-events-none">
            {isExpanded ? 'Click map or press Esc to collapse' : 'Click map to expand'}
          </div>
        </div>
      </div>
    </>
  );
};
