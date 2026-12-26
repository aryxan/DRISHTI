# DRISHTI — Frontend Member 02: AI Threat Intelligence (`frontend_member_2`)

**Module**: AI-Driven Multi-Modal Threat Reasoning & Forensic Intelligence  
**Role**: Frontend Engineer B  
**Repository**: `https://github.com/aryxan/DRISHTI.git`  
**Tech Stack**: React 19, TypeScript 5.7, Vite 6, Tailwind CSS v4, Lucide React  

---

## 1. Overview

`frontend_member_2` is the **AI Intelligence & Threat Reasoning Dashboard** for the DRISHTI C4I security platform. Built with a clean light-slate tactical theme and Inter typography, it enables operators and forensic analysts to inspect AI-generated threat analyses, explainable risk scores, spatial object trajectories, forensic video evidence, correlated OSINT feeds, and chronological audit trails.

The application runs out of the box in **offline mock mode** using local TypeScript fixtures and automatically supports connecting to a FastAPI REST and WebSocket backend via environment variables.

---

## 2. Key Features

### Navigation & Layout
- **Collapsible DRISHTI Sidebar (`SidebarNav.tsx`)**: Clicking the DRISHTI radio icon collapses the sidebar down to an icon-only rail (`w-16`) or expands it back (`w-60`/`w-64`), switching between:
  - `AI Summary & Scores` (displays the active incident's threat score inline)
  - `Trajectory & Forensics`
  - `OSINT Context`
  - `Audit Timeline`
  - `Reason Code Tags`
  - `Threat Overview`
- **Streamlined Header & Operator Menu (`Header.tsx`)**: Displays the portal title and an interactive `operator.b` (`AI ANALYST`) profile button. Clicking it opens a dropdown with operator details (duty status, email, security clearance, assigned station, session timestamp) and a **Sign Out** workflow with confirmation modal and re-sign-in support.
- **Active Incidents Queue Dropdown (`IncidentList.tsx`)**: Positioned directly beneath the header as a single expandable bar showing total loaded incidents, critical/high alert counts, and the currently selected incident. Clicking it opens a multi-column responsive grid with real-time search (ID, title, camera, location) and severity quick filters (`all`, `critical`, `high`, `medium`, `low`).

### Threat Reasoning & Forensic Views
- **Master Incident Header & Triage Controls (`IncidentDetailPanel.tsx`, `StatusControls.tsx`)**: Shows the incident ID, event ID, severity badge, threat score, camera, location, start timestamp, and AI accuracy confidence, along with one-click triage status transitions (`open`, `acknowledged`, `investigating`, `review`, `resolved`).
- **Explainable Reason-Code Tags (`ReasonCodeChips.tsx`)**: Interactive reason-code chips (`#ZONE_INTRUSION`, `#PERIMETER_CROSSING`, etc.) with hover explanations and click-to-filter support.
- **Executive AI Intelligence Summary & Citations (`AISummaryCard.tsx`, `CitationsModal.tsx`)**: Multi-modal AI narrative, key forensic observations, recommended tactical actions, model version metadata, and clickable source citations (`cv_event`, `osint`, `logs`, `rule_engine`) that open a detailed inspector modal.
- **Explainable Threat Score Decomposition (`ThreatScoreExplanation.tsx`)**: Displays DEFCON posture classification (`DEFCON 1`–`DEFCON 4`), overall vs. base prior score, weighted primary risk factors, mitigating factors, and overall risk assessment.
- **Track Trajectory Overlay (`TrackTrajectoryOverlay.tsx`)**: HTML5 `<canvas>` spatial radar rendering bounding boxes, dashed trajectory paths, keyframe points, and per-track focus selectors (`person`, `vehicle`, `drone`, `unattended_bag`).
- **Forensic Evidence Clip Preview (`EvidencePreview.tsx`)**: Simulated forensic video player featuring centered play/pause controls, timeline scrubbing, pre/post buffer metadata (`15s` / `30s`), SHA-256 verification badge, clip download action, and a **Fullscreen View** toggle (`Maximize2` / `Minimize2` or `Esc` to exit).
- **OSINT Context Cards (`OSINTContextCards.tsx`)**: Global threat correlation banner paired with categorized OSINT intelligence cards (`social_media`, `threat_intel`, `public_records`, `geospatial`, `news`) showing verification badges, relevance scores, tags, and external links.
- **Audit Timeline (`TimelineView.tsx`)**: Chronological audit trail logging CV detections, AI analyses, status changes, OSINT correlations, and operator actions.
- **State Indicators (`StateIndicators.tsx`)**: Loading skeletons, error banners, and a stale-analysis warning banner (`StaleAnalysisBanner`) with one-click AI re-analysis refresh when an incident's state changes.

---

## 3. Project Structure

```text
frontend_member_2/
├── index.html                          # HTML entry point (Inter Google Font)
├── package.json                        # Dependencies and npm scripts
├── package-lock.json                   # Locked dependency tree
├── README.md                           # Module documentation
├── tsconfig.json                       # Root TypeScript config
├── tsconfig.app.json                   # App TypeScript compiler config
├── tsconfig.node.json                  # Vite/Node TypeScript config
├── vite.config.ts                      # Vite config (Tailwind plugin, port 3001)
└── src/
    ├── App.tsx                         # Main application shell & layout
    ├── index.css                       # Tailwind CSS v4 & Inter font enforcement
    ├── main.tsx                        # React 19 entry point
    ├── components/
    │   ├── AISummaryCard.tsx
    │   ├── CitationsModal.tsx
    │   ├── CurrentTime.tsx
    │   ├── EvidencePreview.tsx
    │   ├── Header.tsx
    │   ├── IncidentDetailPanel.tsx
    │   ├── IncidentFilters.tsx
    │   ├── IncidentList.tsx
    │   ├── OSINTContextCards.tsx
    │   ├── ReasonCodeChips.tsx
    │   ├── SidebarNav.tsx
    │   ├── StateIndicators.tsx
    │   ├── StatusControls.tsx
    │   ├── ThreatScoreExplanation.tsx
    │   ├── TimelineView.tsx
    │   └── TrackTrajectoryOverlay.tsx
    ├── context/
    │   └── IntelligenceContext.tsx     # Global state, filtering, WS & API orchestration
    ├── fixtures/
    │   ├── mockAISummaries.ts          # Mock AI summaries & threat explanations
    │   ├── mockIncidents.ts            # 5 sample security incidents (inc-1042 .. inc-10424)
    │   ├── mockOSINT.ts                # Mock OSINT context cards
    │   ├── mockTimeline.ts             # Mock chronological audit events
    │   └── mockTracks.ts               # Mock bounding boxes & trajectories
    ├── services/
    │   ├── api.ts                      # REST client with automatic mock fallback
    │   └── websocket.ts                # WebSocket client with simulated mode & auto-reconnect
    └── types/
        ├── ai.ts                       # AISummary, ThreatScoreExplanation, Citation
        ├── incident.ts                 # Incident, IncidentSeverity, IncidentStatus
        ├── osint.ts                    # OSINTContext, OSINTCard
        ├── timeline.ts                 # TimelineEvent
        ├── track.ts                    # TrackTrajectory, BoundingBox, TrajectoryPoint
        └── websocket.ts                # WebSocketMessage, WSConnectionState
```

---

## 4. Getting Started

### Prerequisites
- **Node.js** `>= 18`
- **npm** `>= 9`

### Installation & Local Development
```bash
# Navigate to the frontend_member_2 directory
cd frontend_member_2

# Install dependencies
npm install

# Start the Vite development server (runs on http://localhost:3001/)
npm run dev
```

### Production Build & Preview
```bash
# Type-check with TypeScript and build production bundle into dist/
npm run build

# Preview the production build locally
npm run preview
```

---

## 5. Backend & Environment Configuration

By default, `apiService` (`src/services/api.ts`) and `wsService` (`src/services/websocket.ts`) start in **mock/simulated mode** (`useMock = true`, `isSimulated = true`), falling back to local fixtures automatically if the backend is unreachable.

When connecting to a live backend, configure the following optional environment variables in a `.env` file inside `frontend_member_2/`:

| Variable | Default | Description |
| :--- | :--- | :--- |
| `VITE_API_BASE_URL` | `http://localhost:8000` | Base URL for FastAPI REST endpoints |
| `VITE_WS_BASE_URL` | `ws://localhost:8000/ws/events` | WebSocket URL for real-time event streaming |

### Expected REST Endpoints (`src/services/api.ts`)
- `GET /api/v1/incidents` — Fetch active incidents list
- `GET /api/v1/ai/summary/{incidentId}` — Fetch `AISummary` for an incident
- `GET /api/v1/osint/context/{incidentId}` — Fetch `OSINTContext` for an incident
- `PATCH /api/v1/incidents/{incidentId}/status` — Update incident triage status (`{ status }`)

### Supported WebSocket Message Types (`src/types/websocket.ts`)
- `incident.created`
- `incident.updated`
- `ai.analysis.completed`
- `system.alert`

---

## 6. Canonical TypeScript Data Contracts

All components consume the typed schemas defined under `src/types/`:

- **`Incident`** (`src/types/incident.ts`): `incident_id`, `event_id`, `title`, `severity`, `threat_score`, `confidence`, `camera_id`, `location_name`, `timestamp_start`, `timestamp_end`, `status`, `reason_codes`, `evidence_uri`
- **`AISummary` / `AISummaryByIncident`** (`src/types/ai.ts`): `incident_id`, `summary_text`, `key_findings`, `recommended_actions`, `threat_score_explanation`, `confidence`, `generated_at`, `model_version`, `citations`
- **`OSINTContext` / `OSINTContextByIncident`** (`src/types/osint.ts`): `incident_id`, `cards`, `global_threat_correlation`
- **`TrackTrajectory`** (`src/types/track.ts`): `track_id`, `object_type`, `bounding_box`, `trajectory_points`, `color`, `status`
- **`TimelineEvent`** (`src/types/timeline.ts`): `event_id`, `incident_id`, `timestamp`, `event_type`, `description`, `actor`, `severity`
