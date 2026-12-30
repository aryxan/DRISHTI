import os
from supabase import create_client

# Supabase credentials
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_SECRET_KEY = os.getenv("SUPABASE_SECRET_KEY")

if not SUPABASE_URL or not SUPABASE_SECRET_KEY:
    raise ValueError("Supabase credentials not found")

# Connect to Supabase
supabase = create_client(SUPABASE_URL, SUPABASE_SECRET_KEY)

print("Supabase connected successfully!")

# Change this path to an existing MP4 evidence file
VIDEO_PATH = r"evidence/test.mp4"

BUCKET_NAME = "drishti-evidence"

if not os.path.exists(VIDEO_PATH):
    raise FileNotFoundError(f"Video not found: {VIDEO_PATH}")

# Upload video
file_name = os.path.basename(VIDEO_PATH)
storage_path = f"testing/{file_name}"

with open(VIDEO_PATH, "rb") as video_file:
    result = supabase.storage.from_(BUCKET_NAME).upload(
        path=storage_path,
        file=video_file,
        file_options={
            "content-type": "video/mp4",
            "upsert": "true"
        }
    )

print("Upload successful!")
print("Storage path:", storage_path)
