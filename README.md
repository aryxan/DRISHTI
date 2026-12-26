# DRISHTI — Dynamic Real-Time Intelligence & Surveillance for Holistic Threat Identification

**Team NETRAVYUH** | *SEVA FIRST Innovation Challenge 2026* | *Thapar Institute of Engineering & Technology (TIET)*  
**Faculty Mentor:** Dr. Suresh Raikwar (Professor, CSE, TIET)

---

## Overview

**DRISHTI** is an AI-powered, zero-trust multi-camera intelligence and situational awareness platform designed for perimeter security, critical infrastructure protection, and rapid incident investigation. It unifies **Computer Vision (YOLO11 + ByteTrack)**, **FastAPI + PostgreSQL/Neon**, **local Ollama AI + deterministic threat scoring**, and a **real-time React Command Center** under a strict **human-in-the-loop** model (*AI assists, never enforces autonomously*).

### Core Capabilities
- **Multi-Camera CV (`CV/`):** Real-time person detection, ByteTrack multi-object tracking, perimeter loitering/proximity/zone-breach detection, and SHA-256 hashed evidence generation.
- **Zero-Trust Security Core (`app/`):** FastAPI + PostgreSQL (Neon) + WebSockets (`/ws/alerts`) with 5-role JWT RBAC (`admin`, `operator`, `analyst`, `viewer`, `system`), immutable audit logging, camera quarantine hooks, and strict magic-byte evidence validation (blocking `.php`, scripts, SVG/HTML, and executable uploads).
- **Explainable Local AI (`ai_service/`):** Deterministic `threat_engine` (`0.9601` ROC-AUC on 200-event benchmark) paired with local Ollama (`qwen2.5:3b`) narrative synthesis. Mandatory `human_review_required: true` when `threat_score >= 70.0`, `confidence < 0.6`, or on fallback.
- **Command Center UI (`frontend_member_1/command-center/`):** Live MediaMTX WebRTC (WHEP) & authenticated frame feeds, Leaflet tactical map, live WebSocket incident queue, evidence forensic viewer, and CSV/JSON audit reports.

---

## Repository Structure

| Path | Component |
| :--- | :--- |
| `app/` | FastAPI backend, SQLAlchemy async models (`incidents`, `audit_logs`, `camera_quarantines`, `evidence_blobs`), JWT RBAC |
| `ai_service/` | Local Ollama + deterministic threat scoring microservice (`POST /analyze`) & offline experiments |
| `CV/` | YOLO11 + ByteTrack tracking, loitering detection, and backend ingest client |
| `frontend_member_1/command-center/` | React + TypeScript + Vite Command Center dashboard |
| `contracts/openapi.json` | Canonical OpenAPI specification snapshot |
| `scripts/` | JWT minting (`mint_tokens.py`), scoped mate handoff (`generate_mate_handoff.py`), SQL migrations (`scripts/sql/`) |

---

## Quickstart

### 1. Backend (`app/`)
```bash
cp .env.example .env   # set DATABASE_URL and a strong JWT_SECRET_KEY (>= 16 chars)
python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8000
pytest -v
```

### 2. Local AI Service (`ai_service/`)
```bash
cp ai_service/.env.example ai_service/.env   # set OLLAMA_MODEL=qwen2.5:3b
ollama pull qwen2.5:3b
python3 -m uvicorn ai_service.main:app --host 127.0.0.1 --port 8001
```

### 3. Command Center UI (`frontend_member_1/command-center/`)
```bash
cd frontend_member_1/command-center
npm install
npm run dev
```

---

## Datasets & Benchmarks

Offline evaluation and proxy calibration (`ai_service/experiments/`) use public datasets with strict leakage and privacy isolation (no demographic/biometric columns):

| Dataset | Purpose | Source |
| :--- | :--- | :--- |
| **NariSafe Risk Awareness Dataset** | Proxy risk classification (`XGBoost` test acc `0.8897`, ECE `0.0358`) | [Hugging Face](https://huggingface.co/datasets/avnisinghal001/narisafe-risk-awareness-dataset) |
| **European Squares v1.1** | Crowd & public-space metadata | [Zenodo (DOI: 10.5281/zenodo.18267205)](https://doi.org/10.5281/zenodo.18267205) |
| **MOT17** | Multi-object tracking evaluation | [MOTChallenge](https://motchallenge.net/data/MOT17/) |
| **AI City Challenge** | Multi-camera traffic & surveillance benchmarks | [AI City Challenge](https://www.aicitychallenge.org/) |
| **NYC Open Data (Sensors & Public Safety)** | Unsupervised Isolation Forest temporal/dwell stability | [NYC Pedestrian Sensors](https://data.cityofnewyork.us/Transportation/Bicycle-and-Pedestrian-Count-Sensors/6up2-gnw8) · [NYPD Historic](https://data.cityofnewyork.us/Public-Safety/NYPD-Complaint-Data-Historic/qgea-i56i) |

---

## Prior Art, Patents & IPR Potential

- **Referenced Prior Art Patents:**
  - *Smart Skynet Application Platform* — `CN103269355A`
  - *Facial-Recognition Skynet* — `CN106412502A`
- **DRISHTI Differentiation & IPR Potential:**
  - **Cyber-Resilient Attack Containment:** Zero-trust camera authentication with per-camera network quarantine isolating compromised nodes without disrupting the wider surveillance grid.
  - **Privacy-Preserving Behavioral Analytics:** Rejects unverified biometric/Aadhaar/raw-frame LLM payloads at the API boundary while preserving forensic SHA-256 chain-of-custody.
  - **Explainable Local AI + OSINT Fusion:** Combines deterministic policy scoring with local LLM summaries and human-in-the-loop verification.

---

## Team NETRAVYUH

| Member | Role |
| :--- | :--- |
| **Aryan Gupta** (`aryxan`) | Team Leader — Cybersecurity, FastAPI Backend, RBAC, Network Security & Integration |
| **Diamond Taneja** (`tanejadiamond-cpu`) | Computer Vision & OpenCV — YOLO11, ByteTrack & Event Detection |
| **Dhairya Gumbhir** (`gumbhirdhairya-rgb`) | AI/ML & OSINT — Local Ollama Inference, Threat Scoring & Experiments |
| **Balgopal Rai Singh** (`gopal12390`) | Frontend — Command Center UI, WebRTC/WHEP, Map & Live Alerts |
| **Anish Vaddan** | Team Member |
