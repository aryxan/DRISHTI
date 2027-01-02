import math
from ultralytics import YOLO
import cv2
import os
import pickle
import hashlib
from datetime import datetime
from collections import deque
import requests
from datetime import datetime, timezone
import json
from supabase import create_client
import subprocess
from events.zone_intrusion import ZoneIntrusionDetector

# Backend Authentication
JWT_TOKEN = os.getenv("DRISHTI_SYSTEM_JWT", "").strip()

if not JWT_TOKEN:
    raise ValueError("DRISHTI_SYSTEM_JWT environment variable not found")

print("JWT available:", bool(JWT_TOKEN))
print("Backend authentication token loaded successfully")


# Backend API Configuration
API_URL = "https://drishti-backend-bihp.onrender.com/api/v1/events/ingest"

HEADERS = {
    "Authorization": f"Bearer {JWT_TOKEN}",
    "Content-Type": "application/json"
}

# Supabase Storage Configuration
SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip()
SUPABASE_SECRET_KEY = os.getenv("SUPABASE_SECRET_KEY", "").strip()
SUPABASE_BUCKET = "drishti-evidence"

if not SUPABASE_URL or not SUPABASE_SECRET_KEY:
    raise ValueError("SUPABASE_URL or SUPABASE_SECRET_KEY environment variable not found")

supabase = create_client(SUPABASE_URL, SUPABASE_SECRET_KEY)
print("Supabase Storage client initialized successfully")


# Calculate SHA-256 hash of evidence video
def calculate_sha256(file_path):

    sha256_hash = hashlib.sha256()

    with open(file_path, "rb") as file:

        for chunk in iter(lambda: file.read(4096), b""):
            sha256_hash.update(chunk)

    return sha256_hash.hexdigest()

# Save evidence video and calculate its SHA-256
def save_evidence_video(evidence_frames, event_id):

    if not evidence_frames:
        print("No evidence frames available!")
        return None, None

    evidence_path = os.path.join(
        evidence_folder,
        f"{event_id}.mp4"
    )

    evidence_path = os.path.abspath(evidence_path)

    height, width = evidence_frames[0].shape[:2]

    writer = cv2.VideoWriter(
        evidence_path,
        cv2.VideoWriter_fourcc(*"mp4v"),
        FPS,
        (width, height)
    )

    if not writer.isOpened():
        print("ERROR: Could not create evidence video!")
        writer.release()
        return None, None

    for evidence_frame in evidence_frames:
        writer.write(evidence_frame)

    writer.release()

    if not os.path.exists(evidence_path) or os.path.getsize(evidence_path) == 0:
        print("ERROR: Evidence video was not saved properly!")
        return None, None

    print("Evidence video saved:", evidence_path)

    # Calculate evidence SHA-256
    evidence_hash = calculate_sha256(evidence_path)

    print("Evidence SHA-256:", evidence_hash)

    return evidence_path, evidence_hash

# Compress evidence video using FFmpeg
def compress_evidence_video(input_path):

    output_path = input_path.replace(".mp4", "_compressed.mp4")

    command = [
        "ffmpeg",
        "-y",
        "-i", input_path,
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "23",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-an",
        output_path
    ]

    try:
        subprocess.run(command, check=True)

        if not os.path.exists(output_path) or os.path.getsize(output_path) == 0:
            print("ERROR: Compressed video was not created!")
            return None

        print("Compressed evidence saved:", output_path)
        print("Original size:", round(os.path.getsize(input_path) / (1024 * 1024), 2), "MB")
        print("Compressed size:", round(os.path.getsize(output_path) / (1024 * 1024), 2), "MB")

        return output_path

    except subprocess.CalledProcessError as error:
        print("FFmpeg compression failed:", error)
        return None


# Upload evidence video to Supabase Storage
def upload_evidence_to_supabase(file_path, event_id, event_type):

    if not os.path.exists(file_path):
        print("ERROR: Evidence file does not exist:", file_path)
        return None

    file_size = os.path.getsize(file_path)

    if file_size > 50 * 1024 * 1024:
        print("ERROR: Evidence video exceeds the bucket's 50 MB file limit!")
        return None

    storage_path = f"{event_type}/{event_id}.mp4"

    try:
        with open(file_path, "rb") as video_file:
            supabase.storage.from_(SUPABASE_BUCKET).upload(
                path=storage_path,
                file=video_file,
                file_options={
                    "content-type": "video/mp4",
                    "upsert": "true"
                }
            )

        print("Evidence uploaded to Supabase successfully!")
        print("Supabase storage path:", storage_path)
        return storage_path

    except Exception as error:
        print("Supabase evidence upload failed:", error)
        return None


def process_zone_intrusion_evidence(track_id, evidence_data, partial=False):

    event_id = evidence_data["event_id"]

    if partial:
        event_id += "-PARTIAL"

    evidence_path, _ = save_evidence_video(
        evidence_data["frames"],
        event_id
    )

    if evidence_path is None:
        print("Evidence generation failed for:", event_id)
        return

    try:
        compressed_path = compress_evidence_video(evidence_path)
    except OSError as error:
        print("Zone intrusion compression failed:", error)
        compressed_path = None

    if compressed_path is not None:
        evidence_path = compressed_path
    else:
        print("Compression failed. Original evidence will be used.")

    evidence_hash = calculate_sha256(evidence_path)

    print("Final zone intrusion evidence selected:", evidence_path)
    print("Final zone intrusion SHA-256:", evidence_hash)

    evidence_uri = upload_evidence_to_supabase(
        evidence_path,
        event_id,
        "zone_intrusion"
    )

    if evidence_uri is None:
        print("Event not sent because evidence upload failed.")
        return

    event_payload = {
        "event_id": event_id,
        "camera_id": CAMERA_ID,
        "event_type": "zone_intrusion",
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "zone_id": ZONE_ID,
        "duration_sec": len(evidence_data["frames"]) / FPS,
        "confidence": float(evidence_data["confidence"]),
        "evidence_uri": f"{SUPABASE_BUCKET}/{evidence_uri}",
        "evidence_sha256": evidence_hash,
        "metadata": {
            "track_id": int(track_id),
            "track_count": 1
        }
    }

    if partial:
        event_payload["metadata"]["partial_evidence"] = True

    print("\nZONE INTRUSION DRISHTI EVENT PAYLOAD:")
    print(json.dumps(event_payload, indent=4))

    try:
        response = requests.post(
            API_URL,
            headers=HEADERS,
            json=event_payload,
            timeout=30
        )

        print("\nZONE INTRUSION BACKEND RESPONSE:")
        print("Status Code:", response.status_code)
        print("Response:", response.text)

        if response.status_code == 201:
            print("ZONE INTRUSION EVENT INGESTED SUCCESSFULLY!")
        else:
            print("Backend rejected or could not process the zone intrusion event.")

    except requests.exceptions.RequestException as error:
        print("Zone intrusion backend connection error:", error)


model = YOLO("yolo11n.pt")

video_source = r"D:\DTU hackathon\MOT17 DATASET\MOT17\mot17_reconstructed.mp4"

cap = cv2.VideoCapture(video_source)

if not cap.isOpened():
    raise RuntimeError("ERROR: Could not open input video!")

frame_no = 1
FPS = 30
LOITERING_THRESHOLD = 5

# Camera and Zone Configuration
CAMERA_ID = "cam-gate-01"   #Abhi tumhare paas ek camera aur ek monitoring zone hai, isliye ye fixed values rahengi.
ZONE_ID = "zone-north-gate"

trajectory = {}
zone_entry_time = {}
zone_last_seen_inside = {}
loitering_alerted = set()
people_in_zone = 0
zone_intrusion_detector = ZoneIntrusionDetector()   # Zone Intrusion Detector

# Evidence Video Configuration
PRE_EVENT_SECONDS = 5
POST_EVENT_SECONDS = 5

# Zone Intrusion Evidence Configuration
ZONE_INTRUSION_PRE_EVENT_SECONDS = 2
ZONE_INTRUSION_POST_EVENT_SECONDS = 2

zone_intrusion_frame_buffer = deque(
    maxlen=FPS * ZONE_INTRUSION_PRE_EVENT_SECONDS
)

# Key pending clips by event ID so re-entries for one track remain independent.
zone_intrusion_pending_evidence = {}

frame_buffer = deque(maxlen=FPS * PRE_EVENT_SECONDS)
pending_evidence = {}

evidence_folder = "evidence"
os.makedirs(evidence_folder, exist_ok=True)

# Unique ID for each execution
RUN_ID = datetime.now().strftime("%Y%m%d_%H%M%S")

# Allow small temporary detection gaps without resetting the timer
ZONE_EXIT_GRACE_SECONDS = 1

# Define Monitoring Zone
zone_x1 = 500
zone_y1 = 500
zone_x2 = 1200
zone_y2 = 850


while True:

    ret, frame = cap.read()

    if not ret:
        break

    # YOLO + ByteTrack
    results = model.track(
        frame,
        persist=True,
        tracker="bytetrack.yaml",
        imgsz=960,
        conf=0.25,
        classes=[0],
        verbose=False
    )

    result = results[0]

    # Display tracking output
    output_frame = result.plot(labels=False, conf=False)

    # Store persons triggering loitering alerts in current frame
    loitering_now = []

    # Reset people count for current frame
    people_in_zone = 0

    # Check tracking IDs
    if result.boxes.id is not None:

        track_ids = result.boxes.id.int().cpu().tolist()
        centers = result.boxes.xywh.cpu().tolist()

        confidences = result.boxes.conf.cpu().tolist()

        for track_id, box, confidence in zip(track_ids, centers, confidences):

            center_x = int(box[0])
            center_y = int(box[1])
            w = box[2]
            h = box[3]

            # Calculate bounding box centre
            point_x = center_x
            point_y = center_y

            # Check if bounding box centre is inside monitoring zone
            inside_zone = (
                zone_x1 <= point_x <= zone_x2 and
                zone_y1 <= point_y <= zone_y2
            )

             # Check Zone Intrusion
            intrusion_detected = zone_intrusion_detector.check_intrusion(
                track_id,
                point_x,
                point_y,
                zone_x1,
                zone_y1,
                zone_x2,
                zone_y2
            )

            if intrusion_detected:
                print(
                    f"ZONE INTRUSION ALERT! Person ID: {track_id}"
                )

                 # Start Zone Intrusion Evidence Recording
                # Each outside-to-inside transition starts a clip, even if an
                # earlier clip for this track is still collecting post-event frames.
                event_id = (
                    f"EVT-{CAMERA_ID}-{RUN_ID}-ZONE-INTRUSION-{track_id}-{frame_no}"
                )
                zone_intrusion_pending_evidence[event_id] = {
                    "event_id": event_id,
                    "track_id": track_id,
                    "frames": list(zone_intrusion_frame_buffer),
                    "remaining_frames": FPS * ZONE_INTRUSION_POST_EVENT_SECONDS,
                    "confidence": float(confidence)
                }

                print(
                    f"ZONE INTRUSION EVIDENCE RECORDING STARTED | "
                    f"Person ID: {track_id}"
                )
 
            if inside_zone:

                # Count people currently inside monitoring zone
                people_in_zone += 1

                status = "INSIDE ZONE"
                color = (0, 255, 0)

                # Check whether the person returned within the grace period
                if track_id in zone_last_seen_inside:

                    gap_frames = (
                        frame_no - zone_last_seen_inside[track_id]
                    )

                    if gap_frames > FPS * ZONE_EXIT_GRACE_SECONDS:

                        zone_entry_time[track_id] = frame_no
                        loitering_alerted.discard(track_id)

                # Record first entry frame
                if track_id not in zone_entry_time:
                    zone_entry_time[track_id] = frame_no

                # Update last frame in which person was inside the zone
                zone_last_seen_inside[track_id] = frame_no

                # Calculate time spent inside zone
                frames_inside = (
                    frame_no - zone_entry_time[track_id]
                )

                time_inside = frames_inside / FPS


                # Check loitering
                if time_inside >= LOITERING_THRESHOLD:

                    status = "POSSIBLE LOITERING"
                    color = (0, 0, 255)

                    # Add person ID to current loitering alerts
                    loitering_now.append(track_id)

                    # Generate alert only once
                    if track_id not in loitering_alerted:

                        print(
                            f"LOITERING ALERT! Person ID {track_id} "
                            f"stayed for {time_inside:.2f} seconds"
                        )

                        loitering_alerted.add(track_id)

                        # Start evidence recording
                        if track_id not in pending_evidence:

                            pending_evidence[track_id] = {
                                "frames": list(frame_buffer),
                                "remaining_frames": FPS * POST_EVENT_SECONDS,
                                "duration_sec": time_inside,
                                "confidence": float(confidence)
                            }

                # Normal inside-zone output
                else:
                    # print(
                    #     f"Person ID {track_id} | "
                    #     f"Inside Zone: {time_inside:.2f} seconds"
                    # )
                    pass

            else:

                status = "OUTSIDE ZONE"
                time_inside = 0
                color = (0, 0, 255)

                # Reset entry time when person leaves
                if track_id in zone_last_seen_inside:

                    gap_frames = (
                        frame_no - zone_last_seen_inside[track_id]
                    )

                    if gap_frames > FPS * ZONE_EXIT_GRACE_SECONDS:

                        if track_id in zone_entry_time:
                            del zone_entry_time[track_id]

                        del zone_last_seen_inside[track_id]

                        # Allow a new alert on future entry
                        loitering_alerted.discard(track_id)

            # Draw centre point of bounding box
            cv2.circle(
                output_frame,
                (point_x, point_y),
                5,
                (255, 255, 0),
                -1
            )

            # Display unique ByteTrack ID above each detected person
            cv2.putText(
                output_frame,
                f"ID: {track_id}",
                (center_x, center_y - 70),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (255, 255, 255),
                2
            )

            # Display live zone timer at bounding box centre
            text = f"{status} | {time_inside:.1f}s"

            text_size = cv2.getTextSize(
                text,
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                2
            )[0]

            text_x = center_x - text_size[0] // 2
            text_y = center_y

            cv2.putText(
                output_frame,
                text,
                (text_x, text_y),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                color,
                2
            )

            # Store trajectory
            if track_id not in trajectory:
                trajectory[track_id] = []

            trajectory[track_id].append((center_x, center_y))

    # Display Prominent Loitering Alert Banner

    if loitering_alerted:

        alert_text = (
            "WARNING! POSSIBLE LOITERING | IDs: "
            + ", ".join(map(str, sorted(loitering_alerted)))
        )

        # Draw red alert background
        cv2.rectangle(
            output_frame,
            (0, 0),
            (output_frame.shape[1], 55),
            (0, 0, 200),
            -1
        )

        # Display alert message
        cv2.putText(
            output_frame,
            alert_text,
            (20, 38),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (255, 255, 255),
            2
        )

    # Display Live People Count

    cv2.rectangle(
        output_frame,
        (0, 60),
        (400, 115),
        (40, 40, 40),
        -1
    )

    cv2.putText(
        output_frame,
        f"PEOPLE IN ZONE: {people_in_zone}",
        (15, 98),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8,
        (255, 255, 255),
        2
    )

    # Draw trajectory lines
    for track_id, points in trajectory.items():

        recent_points = points[-30:]

        for i in range(1, len(recent_points)):

            cv2.line(
                output_frame,
                recent_points[i - 1],
                recent_points[i],
                (0, 0, 255),
                2
            )

    # Draw Monitoring Zone
    cv2.rectangle(
        output_frame,
        (zone_x1, zone_y1),
        (zone_x2, zone_y2),
        (0, 255, 0),
        2
    )

    cv2.putText(
        output_frame,
        "MONITORING ZONE",
        (zone_x1, zone_y1 - 30),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.4,
        (0, 255, 0),
        1
    )

    # Store processed frames in rolling buffer
    frame_buffer.append(output_frame.copy())
    # Store frames for Zone Intrusion Evidence
    zone_intrusion_frame_buffer.append(output_frame.copy())

    # Collect Zone Intrusion Post-Event Frames
    completed_zone_intrusion_evidence = []

    # Advance each pending event independently, including overlapping re-entries.
    for event_id, evidence_data in zone_intrusion_pending_evidence.items():
    
        evidence_data["frames"].append(output_frame.copy())
        evidence_data["remaining_frames"] -= 1

        if evidence_data["remaining_frames"] <= 0:
            completed_zone_intrusion_evidence.append(event_id)

    # Save Completed Zone Intrusion Evidence
    for event_id in completed_zone_intrusion_evidence:

        evidence_data = zone_intrusion_pending_evidence.pop(event_id)
        process_zone_intrusion_evidence(
            evidence_data["track_id"],
            evidence_data
        )
        
    # Collect post-event frames and save evidence videos
    completed_evidence = []

    for track_id, evidence_data in pending_evidence.items():

        evidence_data["frames"].append(output_frame.copy())
        evidence_data["remaining_frames"] -= 1

        if evidence_data["remaining_frames"] <= 0:

                    event_id = (
                        f"EVT-{CAMERA_ID}-{RUN_ID}-{track_id}-{frame_no}"
                    )

                    evidence_path, evidence_hash = save_evidence_video(
                            evidence_data["frames"],
                            event_id
                    )

                    if evidence_path is not None:

                            compressed_path = compress_evidence_video(evidence_path)

                            if compressed_path is not None:
                                evidence_path = compressed_path
                                evidence_hash = calculate_sha256(evidence_path)
                            else:
                                print("Compression failed. Original evidence will be used.")

                    if evidence_path is not None and evidence_hash is not None:

                        print("Final evidence selected for upload:", evidence_path)
                        print("Final evidence SHA-256:", evidence_hash)
                        
                        evidence_uri = upload_evidence_to_supabase(
                                evidence_path,
                                event_id,
                                "perimeter_loitering"
                            )

                        if evidence_uri is None:
                            print("Event not sent because evidence upload failed.")
                            completed_evidence.append(track_id)
                            continue

                        event_payload = {
                            "event_id": event_id,
                            "camera_id": CAMERA_ID,
                            "event_type": "perimeter_loitering",
                            "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                            "zone_id": ZONE_ID,
                            "duration_sec": float(evidence_data["duration_sec"]),
                            "confidence": float(evidence_data["confidence"]),
                            "evidence_uri": f"{SUPABASE_BUCKET}/{evidence_uri}",
                            "evidence_sha256": evidence_hash,
                            "metadata": {
                                "track_id": int(track_id),
                                "track_count": 1
                            }
                        }

                        print("\nDRISHTI EVENT PAYLOAD:")
                        print(json.dumps(event_payload, indent=4))
                        
                        try:
                            response = requests.post(
                                 API_URL,
                                 headers=HEADERS,
                                 json=event_payload,
                                 timeout=30
                            )

                            print("\nBACKEND RESPONSE:")
                            print("Status Code:", response.status_code)
                            print("Response:", response.text)

                            if response.status_code == 201:
                                print("DRISHTI EVENT INGESTED SUCCESSFULLY!")
                    
                            else:
                                print("Backend rejected or could not process the event.")

                        except requests.exceptions.RequestException as error:
                            print("Backend connection error:", error)
                    else:
                        print("Evidence generation failed for:", event_id)

                    completed_evidence.append(track_id)

    for track_id in completed_evidence:
        del pending_evidence[track_id]

    cv2.imshow("DRISHTI - ByteTrack", output_frame)

    if cv2.waitKey(30) & 0xFF == ord('q'):
        break

    frame_no += 1


# Save any pending zone intrusion evidence if video ends or user presses q
for event_id, evidence_data in list(zone_intrusion_pending_evidence.items()):

    zone_intrusion_pending_evidence.pop(event_id)
    print(
        f"Saving partial zone intrusion evidence for Person ID "
        f"{evidence_data['track_id']}"
    )
    process_zone_intrusion_evidence(
        evidence_data["track_id"],
        evidence_data,
        partial=True
    )


# Save any pending evidence if video ends or user presses q
for track_id, evidence_data in pending_evidence.items():               

    event_id = (
        f"EVT-{CAMERA_ID}-{RUN_ID}-{track_id}-{frame_no}-PARTIAL"
    )

    print(
        f"Saving partial evidence for Person ID {track_id}"
    )

    evidence_path, evidence_hash = save_evidence_video(
        evidence_data["frames"],
        event_id
    )

    if evidence_path is not None:

        compressed_path = compress_evidence_video(evidence_path)

        if compressed_path is not None:
            evidence_path = compressed_path
            evidence_hash = calculate_sha256(evidence_path)
        else:
            print("Compression failed. Original evidence will be used.")

        print("Partial evidence selected:", evidence_path)
        print("Partial evidence SHA-256:", evidence_hash)

        evidence_uri = upload_evidence_to_supabase(
            evidence_path,
            event_id,
            "perimeter_loitering"
        )

        if evidence_uri is None:
            print("Partial evidence upload failed! Event will not be sent to backend.")
        else:
            print("Partial evidence uploaded successfully!")

            event_payload = {
                "event_id": event_id,
                "camera_id": CAMERA_ID,
                "event_type": "perimeter_loitering",
                "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "zone_id": ZONE_ID,
                "duration_sec": float(evidence_data["duration_sec"]),
                "confidence": float(evidence_data["confidence"]),
                "evidence_uri": f"{SUPABASE_BUCKET}/{evidence_uri}",
                "evidence_sha256": evidence_hash,
                "metadata": {
                    "track_id": int(track_id),
                    "track_count": 1,
                    "partial_evidence": True
                }
            }

            print("\nPARTIAL DRISHTI EVENT PAYLOAD:")
            print(json.dumps(event_payload, indent=4))

            try:
                response = requests.post(
                    API_URL,
                    headers=HEADERS,
                    json=event_payload,
                    timeout=30
                )

                print("\nPARTIAL BACKEND RESPONSE:")
                print("Status Code:", response.status_code)
                print("Response:", response.text)

                if response.status_code == 201:
                    print("PARTIAL DRISHTI EVENT INGESTED SUCCESSFULLY!")
                else:
                    print("Backend rejected or could not process the partial event.")

            except requests.exceptions.RequestException as error:
                print("Partial event backend connection error:", error)

pending_evidence.clear()

cap.release()
cv2.destroyAllWindows()

# Save trajectory
with open("trajectory.pkl", "wb") as file:
    pickle.dump(trajectory, file)

print("Trajectory saved successfully!")


# Total Movement Distance
print("\nTotal Movement Distance:")

for track_id, points in trajectory.items():

    total_distance = 0

    for i in range(1, len(points)):

        x1, y1 = points[i - 1]
        x2, y2 = points[i]

        distance = math.sqrt(
            (x2 - x1)**2 + (y2 - y1)**2
        )

        total_distance += distance

    print("ID:", track_id)
    print("Distance:", round(total_distance, 2), "pixels")


# Movement Displacement
print("\nMovement Displacement:")

for track_id, points in trajectory.items():

    if len(points) < 2:
        continue

    start_x, start_y = points[0]
    end_x, end_y = points[-1]

    displacement = math.sqrt(
        (end_x - start_x)**2 +
        (end_y - start_y)**2
    )

    print("ID:", track_id)
    print("Displacement:", round(displacement, 2), "pixels")


# Tracking Duration
print("\nTracking Duration:")

for track_id, points in trajectory.items():

    duration = len(points) / FPS

    print("ID:", track_id)
    print("Duration:", round(duration, 2), "seconds")


# Print collected trajectories (disabled to avoid lengthy output)

# print("\nTrajectory Data:")
#
# for track_id, points in trajectory.items():
#
#     print("ID:", track_id)
#     print("Coordinates:", points)
#     print("Total Points:", len(points))
