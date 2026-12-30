# # import os
# # import requests
# # from datetime import datetime, timezone

# # # Backend Configuration
# # JWT_TOKEN = os.getenv("DRISHTI_SYSTEM_JWT", "").strip()

# # if not JWT_TOKEN:
# #     raise ValueError("JWT token not found!")

# # API_URL = "https://drishti-backend-bihp.onrender.com/api/v1/events/ingest"

# # HEADERS = {
# #     "Authorization": f"Bearer {JWT_TOKEN}",
# #     "Content-Type": "application/json"
# # }

# # # Manual Event Input
# # event_payload = {
# #     "event_id": "MANUAL-TEST-001",
# #     "camera_id": "cam-gate-01",
# #     "event_type": "perimeter_loitering",
# #     "timestamp": datetime.now(timezone.utc).isoformat(),
# #     "zone_id": "zone-north-gate",
# #     "duration_sec": 45.0,
# #     "confidence": 0.95,
# #     "evidence_uri": "manual-test-evidence.mp4",
# #     "evidence_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
# #     "metadata": {
# #         "source": "manual_testing",
# #         "track_id": 101,
# #         "track_count": 1
# #     }
# # }

# # # Send Event to Backend
# # try:
# #     response = requests.post(
# #         API_URL,
# #         headers=HEADERS,
# #         json=event_payload,
# #         timeout=30
# #     )

# #     print("Status Code:", response.status_code)
# #     print("Backend Response:", response.text)

# # except requests.exceptions.RequestException as error:
# #     print("Connection Error:", error)




# import os
# import requests
# from datetime import datetime, timezone, timedelta

# # Backend Configuration
# JWT_TOKEN = os.getenv("DRISHTI_SYSTEM_JWT", "").strip()

# if not JWT_TOKEN:
#     raise ValueError("JWT token not found!")

# API_URL = "https://drishti-backend-bihp.onrender.com/api/v1/events/ingest"

# HEADERS = {
#     "Authorization": f"Bearer {JWT_TOKEN}",
#     "Content-Type": "application/json"
# }

# # Manual Event Configuration
# EVENT_TYPES = [
#     "perimeter_loitering",
#     "zone_intrusion",
#     "crowd_density",
#     "abandoned_object",
#     "restricted_area_presence"
# ]

# TOTAL_EVENTS = 15

# successful = 0
# failed = 0

# # Send Multiple Events
# for i in range(1, TOTAL_EVENTS + 1):

#     event_type = EVENT_TYPES[(i - 1) % len(EVENT_TYPES)]

#     event_payload = {
#         "event_id": f"MANUAL-TEST-{i:03d}",
#         "camera_id": "cam-gate-01",
#         "event_type": event_type,
#         "timestamp": (
#             datetime.now(timezone.utc) +
#             timedelta(seconds=i)
#         ).isoformat(),
#         "zone_id": "zone-north-gate",
#         "duration_sec": float(30 + i),
#         "confidence": 0.90,
#         "evidence_uri": "manual-test-evidence.mp4",
#         "evidence_sha256": "a" * 64,
#         "metadata": {
#             "source": "manual_testing",
#             "track_id": 100 + i,
#             "track_count": 1
#         }
#     }

#     print(f"\nSending Event {i}/{TOTAL_EVENTS}")
#     print("Event Type:", event_type)

#     try:
#         response = requests.post(
#             API_URL,
#             headers=HEADERS,
#             json=event_payload,
#             timeout=30
#         )

#         print("Status Code:", response.status_code)
#         print("Response:", response.text)

#         if response.status_code == 201:
#             successful += 1
#         else:
#             failed += 1

#     except requests.exceptions.RequestException as error:
#         print("Connection Error:", error)
#         failed += 1

# # Final Summary
# print("\n========== TEST SUMMARY ==========")
# print("Total Events:", TOTAL_EVENTS)
# print("Successful:", successful)
# print("Failed:", failed)
# print("=================================")




import os
import requests
import time
from datetime import datetime, timezone

# Backend Configuration
JWT_TOKEN = os.getenv("DRISHTI_SYSTEM_JWT", "").strip()

if not JWT_TOKEN:
    raise ValueError("JWT token not found!")

API_URL = "https://drishti-backend-bihp.onrender.com/api/v1/events/ingest"

HEADERS = {
    "Authorization": f"Bearer {JWT_TOKEN}",
    "Content-Type": "application/json"
}

# Event Types
EVENT_TYPES = [
    "perimeter_loitering",
    "zone_intrusion",
    "crowd_density",
    "abandoned_object",
    "restricted_area_presence"
]

# Severity Levels
SEVERITY_LEVELS = [
    "critical",
    "high",
    "medium",
    "low"
]

# Test Configuration
CAMERA_ID = "cam-gate-01"
ZONE_ID = "zone-north-gate"

successful = 0
failed = 0
event_number = 1

print("\n========== DRISHTI AI MODEL TEST ==========\n")

for event_type in EVENT_TYPES:

    for severity in SEVERITY_LEVELS:

        event_id = f"MODEL-TEST-{event_number:03d}"

        event_payload = {
            "event_id": event_id,
            "camera_id": CAMERA_ID,
            "event_type": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "zone_id": ZONE_ID,
            "duration_sec": 45.0,
            "confidence": 0.95,
            "evidence_uri": "manual-test-evidence.mp4",
            "evidence_sha256": "a" * 64,
            "metadata": {
                "source": "ai_model_testing",
                "test_case": event_id,
                "expected_severity": severity,
                "track_count": 1
            }
        }

        print(f"\nTest Case: {event_id}")
        print("Event:", event_type)
        print("Expected Severity:", severity)

        try:
            response = requests.post(
                API_URL,
                headers=HEADERS,
                json=event_payload,
                timeout=30
            )

            print("HTTP Status:", response.status_code)
            print("Backend Response:", response.text)

            if response.status_code == 201:
                successful += 1
            else:
                failed += 1

        except requests.exceptions.RequestException as error:
            print("Connection Error:", error)
            failed += 1

        event_number += 1

        time.sleep(0.5)

print("\n========== FINAL TEST SUMMARY ==========")
print("Total Test Cases:", event_number - 1)
print("Successful:", successful)
print("Failed:", failed)
print("========================================")
