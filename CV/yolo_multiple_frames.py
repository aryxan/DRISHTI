
from ultralytics import YOLO

model = YOLO("yolo11n.pt")

base_path = r"D:\DTU hackathon\MOT17 DATASET\MOT17\MOT17\train\MOT17-02-FRCNN"

for frame_no in range(1, 11):

    image_path = base_path + rf"\img1\{frame_no:06d}.jpg"

    results = model(image_path, conf=0.25, classes=[0])

    person_count = len(results[0].boxes)

    print(
        "Frame:", frame_no,
        "| Detected People:", person_count
    )
 