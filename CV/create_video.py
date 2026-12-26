import cv2
import os

folder_path = r"D:\DTU hackathon\MOT17 DATASET\MOT17\MOT17\train\MOT17-02-FRCNN\img1"

output_path = r"D:\DTU hackathon\MOT17 DATASET\MOT17\mot17_reconstructed.mp4"

FPS = 30

frame_no = 1

# Read first frame to get dimensions
first_frame = cv2.imread(
    os.path.join(folder_path, f"{frame_no:06d}.jpg")
)

if first_frame is None:
    print("Could not read first frame!")
    exit()

height, width = first_frame.shape[:2]

# Create video writer
out = cv2.VideoWriter(
    output_path,
    cv2.VideoWriter_fourcc(*"mp4v"),
    FPS,
    (width, height)
)

while True:

    image_path = os.path.join(
        folder_path,
        f"{frame_no:06d}.jpg"
    )

    frame = cv2.imread(image_path)

    if frame is None:
        break

    out.write(frame)

    frame_no += 1

out.release()

print("Video generated successfully!")
print("Total frames:", frame_no - 1)
print("Saved at:", output_path)