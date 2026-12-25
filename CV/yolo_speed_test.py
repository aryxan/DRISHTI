
from ultralytics import YOLO
import time

base_path = r"D:\DTU hackathon\MOT17 DATASET\MOT17\MOT17\train\MOT17-02-FRCNN"

models = ["yolo11n.pt", "yolo11s.pt"]

for model_name in models:

    print("\nTesting:", model_name)

    model = YOLO(model_name)

    # Warm-up
    for i in range(3):
        image_path = base_path + rf"\img1\{i+1:06d}.jpg"
        model(image_path, imgsz=960, conf=0.25, classes=[0], verbose=False)

    total_time = 0

    for frame_no in range(1, 11):

        image_path = base_path + rf"\img1\{frame_no:06d}.jpg"

        start_time = time.perf_counter()

        model(
            image_path,
            imgsz=960,
            conf=0.25,
            classes=[0],
            verbose=False
        )

        end_time = time.perf_counter()

        total_time += (end_time - start_time)

    average_time = total_time / 10

    fps = 1 / average_time

    print("Average Time:", round(average_time * 1000, 2), "ms")
    print("FPS:", round(fps, 2))

