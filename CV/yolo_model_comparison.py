
from ultralytics import YOLO
import pandas as pd

base_path = r"D:\DTU hackathon\MOT17 DATASET\MOT17\MOT17\train\MOT17-02-FRCNN"

gt_path = base_path + r"\gt\gt.txt"

columns = [
    "frame", "id", "x", "y",
    "width", "height", "mark", "class", "visibility"
]

gt = pd.read_csv(gt_path, header=None, names=columns)


def calculate_iou(box1, box2):

    x1 = max(box1[0], box2[0])
    y1 = max(box1[1], box2[1])

    x2 = min(box1[2], box2[2])
    y2 = min(box1[3], box2[3])

    intersection = max(0, x2 - x1) * max(0, y2 - y1)

    area1 = (box1[2] - box1[0]) * (box1[3] - box1[1])
    area2 = (box2[2] - box2[0]) * (box2[3] - box2[1])

    union = area1 + area2 - intersection

    if union == 0:
        return 0

    return intersection / union


models = ["yolo11n.pt", "yolo11s.pt"]

for model_name in models:

    print("\nTesting:", model_name)

    model = YOLO(model_name)

    total_TP = 0
    total_FP = 0
    total_FN = 0

    for frame_no in range(1, 11):

        image_path = base_path + rf"\img1\{frame_no:06d}.jpg"

        results = model(
            image_path,
            conf=0.25,
            imgsz=960,
            classes=[0],
            verbose=False
        )

        pred_boxes = results[0].boxes.xyxy.tolist()

        frame_data = gt[
            (gt["frame"] == frame_no) &
            (gt["mark"] == 1) &
            (gt["class"] == 1)
        ]

        gt_boxes = []

        for _, person in frame_data.iterrows():

            x1 = person["x"]
            y1 = person["y"]
            x2 = x1 + person["width"]
            y2 = y1 + person["height"]

            gt_boxes.append([x1, y1, x2, y2])

        matched_gt = set()

        TP = 0
        FP = 0

        for pred in pred_boxes:

            best_iou = 0
            best_gt_index = -1

            for i, gt_box in enumerate(gt_boxes):

                if i in matched_gt:
                    continue

                iou = calculate_iou(pred, gt_box)

                if iou > best_iou:
                    best_iou = iou
                    best_gt_index = i

            if best_iou >= 0.5:
                TP += 1
                matched_gt.add(best_gt_index)
            else:
                FP += 1

        FN = len(gt_boxes) - len(matched_gt)

        total_TP += TP
        total_FP += FP
        total_FN += FN

    precision = total_TP / (total_TP + total_FP)
    recall = total_TP / (total_TP + total_FN)

    print("TP:", total_TP)
    print("FP:", total_FP)
    print("FN:", total_FN)
    print("Precision:", round(precision, 3))
    print("Recall:", round(recall, 3))
