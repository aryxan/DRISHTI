# DRISHTI Computer Vision --- Complete Worklog

Yeh document ab tak ke Computer Vision experiments ko beginner-friendly
Hinglish mein explain karta hai: humne kya kiya, har technical term ka
meaning kya hai, results kaise samajhne hain, aur next kya pending hai.

## 1. DRISHTI CV ka objective

Computer Vision (CV) part camera images/video ko analyse karke people ki
presence aur movement se related information nikaalega. Abhi humne
dataset understanding, ground-truth visualisation, YOLO person detection
aur detection evaluation par kaam kiya hai.

**Project boundary:** DRISHTI behavioural analytics par focused hai. Hum
face recognition, Aadhaar/watchlist matching ya real-world identity
identify nahi kar rahe. Tracker IDs temporary technical IDs honge, jo ek
camera stream ke andar detections ko link karne ke liye use honge.

------------------------------------------------------------------------

## Part A --- Dataset aur ground truth

### 2. MOT17 dataset

Humne `MOT17-02-FRCNN` sequence use kiya.

-   `img1/`: Video ke individual JPG frames.
-   `gt/gt.txt`: Ground-truth annotations.
-   `det/`: Detection-related dataset data.
-   `seqinfo.ini`: Sequence metadata, jaise image dimensions aur
    sequence information.

**Frame** video ka ek single image hota hai. Video asal mein frames ki
sequence hoti hai.

### 3. Ground truth kya hai?

Ground truth (GT) dataset ki reference annotations hoti hain. Yeh model
ki prediction nahi hoti. Hum model ke output ko GT se compare karke
evaluate karte hain.

Humne `gt.txt` ko Pandas se read kiya. Pandas Python library hai jo rows
aur columns wale data ko handle karti hai. Pandas ka `DataFrame` Excel
table jaisa samajh sakte ho.

Humne column names use kiye:

  Column              Meaning
  ------------------- -------------------------------------
  `frame`             Kis frame ki annotation hai
  `id`                Dataset ka object/track ID
  `x`, `y`            Bounding box ka left-top coordinate
  `width`, `height`   Box ki width aur height
  `mark`              Annotation mark/validity flag
  `class`             Object category
  `visibility`        Object ki visibility value

Pedestrian rows select karne ke liye humne `mark == 1` aur `class == 1`
filter lagaya. Iska matlab sirf marked pedestrian annotations rakhna
tha.

### 4. Bounding box: XYWH aur XYXY

Bounding box object ke around rectangle hota hai.

Ground truth mein coordinates **XYWH** format mein the: - `x`: left
coordinate - `y`: top coordinate - `width`: box ki width - `height`: box
ki height

YOLO prediction **XYXY** format deta hai: - `x1, y1`: top-left corner -
`x2, y2`: bottom-right corner

Conversion:

``` python
x1 = x
y1 = y
x2 = x + width
y2 = y + height
```

Compare karne se pehle dono boxes ko same format mein lana zaroori hai.

------------------------------------------------------------------------

## Part B --- Ground-truth visualisation aur movement

### 5. `dataset_test.py` mein kya kiya?

Humne OpenCV se image load ki aur Pandas se ground truth read ki. Phir
selected frame ke pedestrians ke boxes image par draw kiye.

**OpenCV** image/video processing library hai: - `cv2.imread()` ---
image load. - `cv2.rectangle()` --- rectangle draw. - `cv2.putText()`
--- image par text. - `cv2.imshow()` --- image window mein show. -
`cv2.line()` --- do points ko line se connect.

### 6. Centre point

Bounding box ka centre us rectangle ke beech ka point hai:

``` python
center_x = x + width / 2
center_y = y + height / 2
```

Humne centre points ko red dots ke roop mein display kiya. Centre point
object ki approximate image position represent karta hai.

### 7. Trajectory aur dictionary

**Trajectory** time ke saath object ki positions ka ordered sequence
hai. Example: ek object Frame 1 mein point A par, Frame 2 mein B par aur
Frame 3 mein C par hai. A-B-C uski trajectory hai.

Humne Python dictionary banayi:

``` python
trajectory = {}
```

Dictionary key-value pairs store karti hai: - Key = dataset
person/object ID - Value = us ID ki centre positions ki list

Example structure:

``` python
trajectory[2] = [(100, 200), (110, 205), (120, 210)]
```

Yeh sirf structure samjhane ka example hai. Actual positions dataset
annotations se aati hain.

-   `trajectory[2]` --- ID 2 ki positions.
-   `trajectory[2][0]` --- first stored position.
-   `trajectory[2][-1]` --- last stored position.

Agar kisi ID ki annotation kuch frames mein missing ho, toh list mein
sirf available positions store hoti hain; missing frames ke placeholders
automatically nahi bante.

Humne consecutive centre points ko `cv2.line()` se connect kiya, jisse
blue trajectory lines bani. Yeh ground-truth trajectories thi, YOLO
predictions nahi.

### 8. Displacement vs total travelled distance

**Displacement** first point aur last point ke beech straight-line
distance hai.

**Total travelled distance** consecutive positions ke beech distances ka
sum hai.

Euclidean distance formula:

``` python
distance = math.sqrt(
    (x2 - x1)**2 + (y2 - y1)**2
)
```

Easy difference: - Displacement: start se end tak seedha distance. -
Total distance: beech mein follow kiye gaye path ki length.

Humare results pixels mein the, metres mein nahi. Metres nikalne ke liye
camera calibration/pixel-to-world mapping chahiye.

Sirf zero displacement se loitering prove nahi hoti: koi person move
karke wapas starting point par aa sakta hai. Loitering ke liye
continuous positions, time duration aur zone context chahiye.

------------------------------------------------------------------------

## Part C --- YOLO person detection

### 9. YOLO kya hai?

YOLO ka full form **You Only Look Once** hai. Yeh object detection model
family hai.

Object detection ka matlab: 1. Image mein object locate karna. 2. Object
ki class/category predict karna. 3. Prediction ke saath confidence score
dena.

Humne Ultralytics package install kiya:

``` powershell
python -m pip install ultralytics
```

Installed Ultralytics package version `8.4.254` tha. Yeh Python package
ka version hai, model ka naam nahi.

### 10. Pretrained model

Humne model load kiya:

``` python
model = YOLO("yolo11n.pt")
```

-   `YOLO(...)` Ultralytics se model load karta hai.
-   `yolo11n.pt` YOLO11 nano pretrained weights file hai.
-   `.pt` PyTorch weights file ka common extension hai.
-   Pretrained ka matlab model pehle se training data par train ho chuka
    hai.

Baad mein humne `yolo11s.pt` bhi test kiya. `n` nano aur `s` small model
variant ko refer karta hai.

### 11. YOLO ka high-level workflow

1.  Image model ko di jaati hai.
2.  Neural network visual features process karta hai.
3.  Model possible object locations aur classes predict karta hai.
4.  Confidence threshold se weak detections filter hoti hain.
5.  NMS (Non-Maximum Suppression) overlapping duplicate predictions ko
    reduce karta hai.
6.  Final boxes, classes aur confidence scores milte hain.

**Neural network** model ka computational system hai jo training ke
dauraan visual patterns seekhta hai. Features edges, shapes, textures
aur body-like patterns ho sakte hain. Model in patterns ke basis par
predictions karta hai; yeh human-like understanding nahi hai.

### 12. Person class ID

Humne use kiya:

``` python
class_id = int(box.cls[0])

if class_id == 0:
```

COCO class mapping mein class ID `0` person ko represent karta hai.
Isliye humne sirf person detections rakhe.

### 13. Confidence score

Confidence score model ka prediction score hai. Example `Person: 0.87`
ka matlab model ne us detection ko person class ke liye 0.87 score diya.

Yeh guarantee nahi hai ki detection 87% probability se correct hai.
Confidence score ko calibrated probability samajhna sahi nahi hoga.

``` python
confidence = float(box.conf[0])
```

### 14. `yolo_test.py`

Is file mein humne: - pretrained YOLO model load kiya, - ek image input
di, - person class detections filter ki, - green bounding boxes draw
kiye, - confidence score show kiya.

Yeh humara first working YOLO person-detection test tha.

------------------------------------------------------------------------

## Part D --- Confidence threshold experiment

### 15. Confidence threshold kya karta hai?

Threshold minimum confidence score hai jiske neeche detection reject
hoti hai.

``` python
results = model(image_path, conf=0.50)
```

-   `conf=0.25`: score 0.25 ya higher detections rakho.
-   `conf=0.50`: score 0.50 ya higher rakho.
-   `conf=0.75`: score 0.75 ya higher rakho.

Threshold badhane par usually detections kam hoti hain. False positives
kam ho sakte hain, lekin real people bhi miss ho sakte hain.

### 16. 10-frame threshold results

Frames 1--10, image size 640, IoU threshold 0.5:

  Confidence     TP   FP    FN   Precision   Recall
  ------------ ---- ---- ----- ----------- --------
  0.25           62   35   158       0.639    0.282
  0.50           40    5   180       0.889    0.182
  0.75           28    0   192       1.000    0.127

Meaning: - 0.25 par zyada detections aur zyada false positives. - 0.50
par precision higher, recall lower. - 0.75 par is small test mein sab
predictions match hui, isliye measured precision 1.0 thi; lekin 192 GT
annotations miss hui.

**Precision 1.0 ka matlab perfect detector nahi.** Sirf itna ki is test
mein jo predictions aayi, sab matching rule ke according match hui.

------------------------------------------------------------------------

## Part E --- Ground truth ke against evaluation

### 17. IoU kya hai?

IoU = **Intersection over Union**. Yeh predicted box aur ground-truth
box ke overlap ko measure karta hai.

-   Intersection: dono boxes ka common area.
-   Union: dono boxes ko mila kar total covered area.

IoU 0 se 1 ke beech hota hai: - 0 = no overlap. - 1 = boxes exactly
same.

Humne match rule use kiya: `IoU >= 0.5`.

### 18. TP, FP, FN

-   **TP (True Positive):** YOLO prediction ko ek ground-truth
    pedestrian box se required IoU match mila.
-   **FP (False Positive):** YOLO prediction ko kisi available GT
    pedestrian box se required match nahi mila.
-   **FN (False Negative):** GT pedestrian box ke liye koi YOLO
    prediction match nahi hui.

Ek GT box ko ek se zyada predictions ke liye TP nahi maana ja sakta.
Humne `matched_gt = set()` se matched GT indices store kiye.

**Evaluation limitation:** Humara matching greedy aur
prediction-order-based hai. Har prediction apne waqt par available GT
boxes mein highest IoU choose karti hai. Yeh globally optimal matching
guarantee nahi karta. Official MOT evaluation mein dataset-specific
ignore rules aur standard evaluation tools bhi use hote hain. Isliye
humare scores preliminary custom-evaluation scores hain, official MOT17
benchmark scores nahi.

### 19. Precision aur recall

**Precision**: model ki predictions mein se kitni correct matches thi?

``` text
Precision = TP / (TP + FP)
```

**Recall**: ground truth mein se kitne objects match hue?

``` text
Recall = TP / (TP + FN)
```

Yaad rakhne ka simple tareeka: - Precision: "Jo detect kiya, usmein
kitna sahi?" - Recall: "Jo hona chahiye tha, usmein kitna pakda?"

### 20. Frame 1 result

-   GT = 22
-   YOLO predictions = 9
-   TP = 7
-   FP = 2
-   FN = 15
-   Precision = 7/9 = 0.778 (77.8%)
-   Recall = 7/22 = 0.318 (31.8%)

### 21. Frames 1--10 results

        Frame        GT   Predictions       TP       FP        FN
  ----------- --------- ------------- -------- -------- ---------
            1        22             9        7        2        15
            2        22             9        6        3        16
            3        22             9        6        3        16
            4        22             9        6        3        16
            5        22             9        6        3        16
            6        22             9        7        2        15
            7        22            11        6        5        16
            8        22            10        5        5        17
            9        22            11        7        4        15
           10        22            11        6        5        16
    **Total**   **220**        **97**   **62**   **35**   **158**

Aggregate: - Precision = 62 / (62 + 35) = 0.639 (63.9%). - Recall = 62 /
(62 + 158) = 0.282 (28.2%).

Yeh sirf 10 frames ka preliminary experiment hai.

------------------------------------------------------------------------

## Part F --- Image size experiment

### 22. `imgsz` kya hai?

`imgsz` YOLO inference ke input sizing ko control karta hai:

``` python
results = model(
    image_path,
    conf=0.25,
    imgsz=960,
    classes=[0]
)
```

Ultralytics image ko model-compatible dimensions mein resize/letterbox
karta hai. Higher input size small/distant objects ki detail preserve
karne mein help kar sakta hai, lekin processing time aur memory use bhi
badh sakta hai.

### 23. Results: 640 vs 960

YOLO11n, confidence 0.25, IoU threshold 0.5, same 10 frames:

  Metric        Size 640   Size 960
  ----------- ---------- ----------
  TP                  62         96
  FP                  35         19
  FN                 158        124
  Precision        63.9%      83.5%
  Recall           28.2%      43.6%

Size 960 par 34 extra GT matches, 16 fewer FP aur 34 fewer FN mile. Is
particular test mein size 960 better raha. Larger dataset par
re-validation zaroori hai.

------------------------------------------------------------------------

## Part G --- YOLO11n vs YOLO11s

### 24. Model variants

Humne compare kiya: - `yolo11n.pt`: Nano variant. - `yolo11s.pt`: Small
variant.

Same settings: frames 1--10, image size 960, confidence 0.25, IoU
threshold 0.5.

### 25. Results

  Metric        YOLO11n   YOLO11s
  ----------- --------- ---------
  TP                 96       104
  FP                 19        27
  FN                124       116
  Precision       83.5%     79.4%
  Recall          43.6%     47.3%

YOLO11n ki precision higher thi aur FP kam the. YOLO11s ne 8 extra GT
people match kiye, 8 fewer FN diye, lekin 8 extra FP bhi diye.

------------------------------------------------------------------------

## Part H --- Speed test

### 26. Inference kya hai?

Inference ka matlab trained model ko input dena aur usse prediction
lena.

Humne `time.perf_counter()` se prediction call ka elapsed time measure
kiya:

``` python
start_time = time.perf_counter()
model(image_path, imgsz=960, conf=0.25, classes=[0], verbose=False)
end_time = time.perf_counter()

elapsed = end_time - start_time
```

Elapsed time seconds mein hota hai. Milliseconds ke liye 1000 se
multiply kiya.

### 27. Average time aur FPS

Average time = 10 frames ke total measured time / 10.

**FPS** = Frames Per Second. Agar ek frame process hone mein average `t`
seconds lagte hain, toh estimated FPS `1/t` hai.

Humne 3 warm-up calls bhi kiye. Warm-up initial model/runtime setup ka
effect measured calls se alag rakhne mein help karta hai.

### 28. Speed results

  Metric                 YOLO11n     YOLO11s
  -------------------- --------- -----------
  Average time/frame     87.4 ms   180.17 ms
  FPS                      11.44        5.55

YOLO11n faster tha. Yeh Ultralytics ke complete image prediction call ka
measured time hai; sirf neural-network forward pass ka time nahi. Ismein
preprocessing/postprocessing overhead bhi aa sakta hai. Actual live
video throughput hardware, decoding, tracking, batching aur camera count
par depend karega.

------------------------------------------------------------------------

## Part I --- Current model selection

### 29. Current experimental baseline

``` text
Model: YOLO11n
Image size: 960
Confidence threshold: 0.25
Class filter: Person (class 0)
```

YOLO11n ko baseline isliye rakha: - Precision 83.5%, YOLO11s ke 79.4% se
higher. - Measured speed 11.44 FPS, YOLO11s ke 5.55 FPS se higher. -
Average time/frame 87.4 ms, YOLO11s ke 180.17 ms se lower.

YOLO11s alternative rahega kyunki uska recall 47.3% tha, jo YOLO11n ke
43.6% se higher hai.

**Yeh final production decision nahi hai.** Larger dataset, tracking
performance aur actual video-stream testing ke baad selection revise ho
sakti hai.

------------------------------------------------------------------------

## Part J --- Files jo humne banayi

  -----------------------------------------------------------------------
  File                                Purpose
  ----------------------------------- -----------------------------------
  `dataset_test.py`                   Dataset/GT load, visualisation,
                                      centre points, trajectories aur
                                      movement distance

  `yolo_test.py`                      Single-image YOLO person detection
                                      aur confidence display

  `yolo_multiple_frames.py`           10 frames par detected people count

  `yolo_evaluation.py`                Frame 1 evaluation

  `yolo_evaluation_10frames.py`       Frames 1--10 par TP, FP, FN,
                                      precision, recall

  `yolo_threshold_comparison.py`      Confidence 0.25, 0.50, 0.75 compare

  `yolo_image_size_test.py`           Image sizes 640 aur 960 compare

  `yolo_model_comparison.py`          YOLO11n vs YOLO11s compare

  `yolo_speed_test.py`                Model prediction time aur FPS
                                      measure

  `MODEL_SELECTION.md`                Model-selection decision aur
                                      results document
  -----------------------------------------------------------------------

------------------------------------------------------------------------

## Part K --- Technical glossary

  -----------------------------------------------------------------------
  Term                                Simple meaning
  ----------------------------------- -----------------------------------
  Computer Vision                     Images/videos ko computer se
                                      analyse karwana

  Dataset                             Images/videos aur related data ka
                                      collection

  Frame                               Video ka ek image

  Annotation                          Image mein object ki labelled
                                      information

  Ground Truth                        Reference/correct annotation

  Bounding Box                        Object ke around rectangle

  XYWH                                Left, top, width, height format

  XYXY                                Top-left aur bottom-right
                                      coordinates

  Centre Point                        Bounding box ka middle point

  Trajectory                          Time ke saath positions ka ordered
                                      path

  Displacement                        Start aur end ka straight-line
                                      distance

  Total Distance                      Consecutive movement distances ka
                                      sum

  YOLO                                Object detection model family

  Pretrained Model                    Pehle se trained model

  Inference                           Trained model se prediction lena

  Class ID                            Object category ka numeric label

  Confidence                          Model ka prediction score

  Confidence Threshold                Detection rakhne ka minimum score

  IoU                                 Predicted aur GT boxes ka overlap
                                      measure

  TP                                  Correctly matched detection

  FP                                  Unmatched extra prediction

  FN                                  Ground-truth object jiska match
                                      nahi mila

  Precision                           Predictions mein correct matches ka
                                      proportion

  Recall                              Ground-truth objects mein matched
                                      objects ka proportion

  FPS                                 Frames per second

  Inference Time                      Prediction call ka elapsed time

  NMS                                 Duplicate overlapping detections ko
                                      reduce karna

  Warm-up                             Runtime/model ko ready karne ke
                                      initial calls

  Baseline                            Further experiments ke liye
                                      starting configuration

  ByteTrack                           Consecutive frames ke detections
                                      associate karke temporary track IDs
                                      maintain karne wala tracker
  -----------------------------------------------------------------------

------------------------------------------------------------------------

## Part L --- Abhi kya pending hai?

Abhi tak humne person detection aur preliminary detection evaluation ki
hai. Tracking aur behavioural analytics abhi complete nahi hue.

Next planned milestones:

1.  **ByteTrack:** Consecutive frames ke detections associate karke
    temporary track IDs maintain karna.
2.  **Tracking visualisation:** Frames par temporary IDs show karna.
3.  **Model-based trajectories:** YOLO + tracker ke output se centre
    positions store karna.
4.  **Behavioural analysis:** Movement duration, loitering aur
    zone-breach logic explore karna.
5.  **Video-stream test:** Continuous video par speed aur stability
    check karna.
6.  **Backend integration:** Validated behavioural event ko DRISHTI ke
    defined event schema ke according backend tak bhejna.

## Final recap

Humne dataset samjha, ground truth visualise ki, centre points aur
trajectories banayi, movement distances calculate ki, YOLO person
detection chalayi, confidence thresholds compare kiye, IoU-based custom
evaluation banayi, image size compare ki, YOLO11n aur YOLO11s compare
kiye, aur speed test kiya.

**Current baseline:** YOLO11n, `imgsz=960`, `conf=0.25`, person class
only.

**Next major milestone:** ByteTrack-based anonymous within-camera
tracking.

Yaad rakho: - YOLO batata hai frame mein person kahan detect hua. -
Tracker consecutive frames ke detections ko associate karke temporary ID
maintain karta hai. - Behavioural analytics movement aur time-based
patterns ko analyse karti hai.
