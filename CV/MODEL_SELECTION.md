
# DRISHTI - YOLO Model Selection

## 1. Objective
To select a suitable YOLO model for person detection
in the DRISHTI Computer Vision pipeline.

## 2. Dataset
- Dataset: MOT17
- Sequence: MOT17-02-FRCNN
- Frames evaluated: 10
- Detection class: Person (Class ID 0)

## 3. Experimental Configuration
- Confidence threshold: 0.25
- IoU threshold: 0.50
- Image size: 960
- Models compared: YOLO11n and YOLO11s

## 4. Results

| Metric | YOLO11n | YOLO11s |
|---|---:|---:|
| True Positives | 96 | 104 |
| False Positives | 19 | 27 |
| False Negatives | 124 | 116 |
| Precision | 83.5% | 79.4% |
| Recall | 43.6% | 47.3% |
| Average time/frame | 87.4 ms | 180.17 ms |
| FPS | 11.44 | 5.55 |

## 5. Final Selection

Selected baseline: YOLO11n

### Reason
- Higher precision.
- Faster inference.
- Lower processing time per frame.
- Suitable starting point for further tracking experiments.

YOLO11s is retained as an alternative because
it achieved higher recall.

## 6. Important Note
These are preliminary results from 10 frames of
MOT17-02-FRCNN using custom IoU-based matching.

The selected model and configuration will be
re-evaluated on a larger dataset before deployment.
