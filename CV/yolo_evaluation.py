import cv2
from ultralytics import YOLO
import pandas as pd

# Load model
model = YOLO("yolo11n.pt")

base_path = r"D:\DTU hackathon\MOT17 DATASET\MOT17\MOT17\train\MOT17-02-FRCNN"

# Load ground truth
gt_path = base_path + r"\gt\gt.txt"

columns = [
    "frame", "id", "x", "y",
    "width", "height", "mark", "class", "visibility"
]

gt = pd.read_csv(gt_path, header=None, names=columns)

# Select Frame 1 ground truth
frame_data = gt[
    (gt["frame"] == 1) &
    (gt["mark"] == 1) &
    (gt["class"] == 1)
]

# Convert ground truth boxes to XYXY
gt_boxes = []

for _, person in frame_data.iterrows():
    x1 = person["x"]
    y1 = person["y"]
    x2 = x1 + person["width"]
    y2 = y1 + person["height"]

    gt_boxes.append([x1, y1, x2, y2])

# Run YOLO on Frame 1
image_path = base_path + r"\img1\000001.jpg"

results = model(image_path, conf=0.25, classes=[0])

pred_boxes = results[0].boxes.xyxy.tolist()

# IoU calculation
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



# Match predictions with ground truth

matched_gt = set()
matched_predictions = set()

TP = 0
FP = 0

for pred_index, pred in enumerate(pred_boxes):

    best_iou = 0
    best_gt_index = -1

    for gt_index, gt_box in enumerate(gt_boxes):

        if gt_index in matched_gt:
            continue

        iou = calculate_iou(pred, gt_box)

        if iou > best_iou:
            best_iou = iou
            best_gt_index = gt_index

    if best_iou >= 0.5:
        TP += 1
        matched_gt.add(best_gt_index)
        matched_predictions.add(pred_index)

    else:
        FP += 1

FN = len(gt_boxes) - len(matched_gt)



# Load original image
image = cv2.imread(image_path)

# Store matched prediction indices
matched_predictions = set()

# Draw Ground Truth boxes
for i, gt_box in enumerate(gt_boxes):

    x1, y1, x2, y2 = map(int, gt_box)

    if i in matched_gt:
        color = (0, 255, 0)
        label = "TP"
    else:
        color = (0, 255, 255)
        label = "FN"

    cv2.rectangle(image, (x1, y1), (x2, y2), color, 2)

    cv2.putText(
        image, label, (x1, y1 - 5),
        cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2
    )

# Draw unmatched YOLO predictions as FP
for i, pred in enumerate(pred_boxes):

    if i not in matched_predictions:

        x1, y1, x2, y2 = map(int, pred)

        cv2.rectangle(
            image, (x1, y1), (x2, y2), (0, 0, 255), 2
        )

        cv2.putText(
            image, "FP", (x1, y1 - 5),
            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 2
        )

cv2.imshow("YOLO Evaluation - Frame 1", image)
cv2.waitKey(0)
cv2.destroyAllWindows()



print("\n--- YOLO EVALUATION: FRAME 1 ---")
print("Ground Truth:", len(gt_boxes))
print("YOLO Predictions:", len(pred_boxes))
print("True Positives:", TP)
print("False Positives:", FP)
print("False Negatives:", FN)

precision = TP / (TP + FP) if TP + FP else 0
recall = TP / (TP + FN) if TP + FN else 0

print("Precision:", round(precision, 3))
print("Recall:", round(recall, 3))
