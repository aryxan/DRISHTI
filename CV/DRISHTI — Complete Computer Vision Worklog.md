
# DRISHTI 👁️
### Dynamic Real-Time Integrated Surveillance for Human Threat Intelligence

## Overview

DRISHTI is an AI-powered, behaviour-focused video analytics platform designed to detect and monitor potentially suspicious activities in real time.

The system processes video feeds from MP4 files and CCTV/RTSP cameras using computer vision and object tracking. It analyses movement patterns, detects predefined behavioural events, and generates evidence-backed incident reports.

DRISHTI follows a privacy-first approach. It does not use facial recognition or real-world identity identification.

## Key Features

- **Person Detection:** Detects people using YOLO11n.
- **Multi-Object Tracking:** Uses ByteTrack to assign temporary tracking IDs.
- **Trajectory Tracking:** Records movement paths of detected persons.
- **Zone Monitoring:** Analyses activity within predefined zones.
- **Perimeter Loitering Detection:** Detects prolonged presence near designated areas.
- **Evidence Generation:** Captures short video clips associated with detected events.
- **Video Compression:** Uses FFmpeg to reduce evidence file sizes.
- **SHA-256 Verification:** Generates hashes to verify evidence integrity.
- **Backend Integration:** Sends event metadata and evidence references to the FastAPI backend.
- **Multiple Video Inputs:** Supports MP4 input, with RTSP integration planned.

## Event Detection Categories

DRISHTI uses the following event taxonomy:

1. `perimeter_loitering`
2. `zone_intrusion`
3. `crowd_density`
4. `abandoned_object`
5. `restricted_area_presence`

Currently, the primary implemented event is `perimeter_loitering`. The remaining event categories are planned for subsequent development.

## Computer Vision Pipeline

### 1. Dataset

The MOT17 dataset is used for experimentation and evaluation.

Current dataset sequence:

- MOT17-02-FRCNN
- `img1`: Contains video frames.
- `gt/gt.txt`: Contains ground-truth annotations.
- `det`: Contains detection results.
- `seqinfo.ini`: Contains sequence information such as frame rate and dimensions.

### 2. Ground Truth Processing

Ground-truth annotations are processed using Pandas.

The MOT17 annotation format contains:

`frame, id, x, y, width, height, mark, class, visibility`

Bounding boxes are converted from XYWH to XYXY format:

```python
x1 = x
y1 = y
x2 = x + width
y2 = y + height
```

Valid annotations are filtered using the appropriate `mark` and person-class values.

### 3. Person Detection

The pipeline uses YOLO11n for person detection.

Current baseline configuration:

| Parameter | Value |
|---|---|
| Model | YOLO11n |
| Image Size | 960 |
| Confidence Threshold | 0.25 |
| Class | Person (0) |
| Input FPS | 30 |

### 4. Object Tracking

ByteTrack is integrated with YOLO to maintain temporary tracking IDs across consecutive frames.

The tracking implementation uses:

```python
model.track(
    frame,
    persist=True,
    tracker="bytetrack.yaml"
)
```

These IDs are used for trajectory analysis and behavioural event detection within the camera stream.

### 5. Perimeter Loitering Detection

The current implementation monitors predefined zones and analyses how long a tracked person remains in the designated area.

Current configuration:

- Camera ID: `cam-gate-01`
- Zone ID: `zone-north-gate`
- Loitering Threshold: 5 seconds
- Tracking: ByteTrack

When the duration threshold is reached, the system generates a `perimeter_loitering` event.

## Evidence Processing Pipeline

DRISHTI generates short video evidence clips associated with detected events.

### Evidence Workflow

1. Capture video frames before and after an event.
2. Generate the evidence video.
3. Compress the video using FFmpeg.
4. Calculate the SHA-256 hash of the compressed file.
5. Upload the evidence to Supabase Storage.
6. Send event metadata and evidence references to the FastAPI backend.

### Video Compression

Evidence videos are compressed using H.264 encoding.

Current FFmpeg configuration:

- Video Codec: H.264 (`libx264`)
- Preset: `medium`
- CRF: `23`
- Pixel Format: `yuv420p`
- Fast Start: Enabled
- Audio: Disabled

Compression reduces storage requirements and improves evidence transfer efficiency.

### Evidence Storage

Supabase Storage is used to store evidence videos.

Bucket:

`drishti-evidence`

Object path format:

```text
perimeter_loitering/{event_id}.mp4
```

The bucket is configured as private.

SHA-256 hashes are calculated after compression to maintain consistency between the uploaded evidence and its integrity hash.

## Backend Integration

The computer vision pipeline communicates with the DRISHTI backend using a FastAPI ingestion endpoint.

**API Endpoint:**

```text
POST /api/v1/events/ingest
```

Backend URL:

```text
https://drishti-backend-bihp.onrender.com
```

Authentication is handled through a Bearer JWT token.

The event payload includes:

- `event_id`
- `camera_id`
- `event_type`
- `timestamp`
- `zone_id`
- `duration_sec`
- `confidence`
- `evidence_uri`
- `evidence_sha256`
- `metadata`

Both normal and partial evidence event ingestion have been tested successfully, returning HTTP 201 responses.

## Technology Stack

| Component | Technology |
|---|---|
| Programming Language | Python |
| Computer Vision | OpenCV |
| Object Detection | YOLO11n |
| Object Tracking | ByteTrack |
| Data Processing | Pandas |
| Video Processing | FFmpeg |
| Backend | FastAPI |
| Frontend | React |
| Database | PostgreSQL |
| Evidence Storage | Supabase Storage |
| Evidence Integrity | SHA-256 |
| Video Input | MP4 / RTSP (RTSP integration planned) |

## Environment Variables

The following environment variables are required:

```env
DRISHTI_SYSTEM_JWT=your_backend_jwt
SUPABASE_URL=your_supabase_project_url
SUPABASE_SECRET_KEY=your_supabase_secret_key
```

**Important:** Never commit `.env` files or secret keys to GitHub. Keep privileged Supabase credentials on the server side.

## Project Structure

```text
DRISHTI/
│
├── CV/
│   ├── bytetrack_test.py
│   └── ...
│
├── backend/
│   └── ...
│
├── frontend/
│   └── ...
│
├── README.md
└── .gitignore
```

## Current Implementation Status

### Completed

- YOLO11n person detection.
- ByteTrack integration.
- Temporary tracking ID assignment.
- Person trajectory tracking.
- Perimeter loitering detection.
- Pre-event and post-event evidence generation.
- Partial evidence generation.
- FFmpeg evidence compression.
- SHA-256 evidence verification.
- Supabase evidence upload.
- FastAPI event ingestion.
- Successful normal and partial event ingestion testing.

### Upcoming Development

- Zone intrusion detection.
- Crowd density analysis.
- Abandoned object detection.
- Restricted area presence detection.
- RTSP camera integration through MediaMTX.
- Frontend evidence playback and incident visualization.
- Dynamic ON/OFF overlay display for bounding boxes and trajectories.

## Privacy and Security

DRISHTI is designed around privacy-conscious video analytics.

- No facial recognition.
- No real-world identity identification.
- No identity database or watchlist matching.
- Temporary tracking IDs are used only for video analytics.
- Evidence is stored in a private Supabase bucket.
- Backend communication uses JWT authentication.
- SHA-256 hashes support evidence integrity verification.

## Future Scope

DRISHTI aims to develop into a unified video analytics platform capable of processing multiple camera feeds, detecting different behavioural events, and providing evidence-backed incident information through a centralized dashboard.

The system will progressively integrate additional event detection modules, live camera streaming, and improved evidence visualization.

---

**DRISHTI — Behaviour-Focused, Privacy-First Intelligent Video Analytics.**
