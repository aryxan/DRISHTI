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