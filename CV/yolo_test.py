
from ultralytics import YOLO
import cv2

# Load YOLO pretrained model
model = YOLO("yolo11n.pt")

# Load an image
image_path = r"D:\DTU hackathon\MOT17 DATASET\MOT17\MOT17\train\MOT17-02-FRCNN\img1\000020.jpg"

# Run detection
results = model(
    image_path,
    conf=0.75
)

# Display detected objects
for result in results:
    for box in result.boxes:

        class_id = int(box.cls[0])

        # Only detect persons
        if class_id == 0:

            x1, y1, x2, y2 = map(int, box.xyxy[0])

            confidence = float(box.conf[0])

            cv2.putText(
                result.orig_img,
                f"Person: {confidence:.2f}",
                (x1, y1 - 10),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (0, 255, 0),
                2
            )

            cv2.rectangle(
                result.orig_img,
                (x1, y1),
                (x2, y2),
                (0, 255, 0),
                2
            )

cv2.imshow("YOLO Person Detection", results[0].orig_img)
cv2.waitKey(0)
cv2.destroyAllWindows()
