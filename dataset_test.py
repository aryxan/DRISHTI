import cv2
import pandas as pd
import math


frame_no = 20

# Paths
base_path = r"D:\DTU hackathon\MOT17 DATASET\MOT17\MOT17\train\MOT17-02-FRCNN"

image_path = base_path + r"\img1\0000" + str(frame_no) + ".jpg"
gt_path = base_path + r"\gt\gt.txt"

# Read image
image = cv2.imread(image_path)

if image is None:
    print("Image not found:", image_path)
    exit()

print("Image path:", image_path)
print("Frame number:", frame_no)


# 4. Read ground truth file
columns = [
    "frame", "id", "x", "y",
    "width", "height", "mark", "class", "visibility"
]

gt = pd.read_csv(gt_path, header=None, names=columns)



# Store trajectory of every person
trajectory = {}

# Get valid people from Frame 1 to Frame 20
data = gt[
    (gt["frame"] <= 20) &
    (gt["mark"] == 1) &
    (gt["class"] == 1)
]

# Process each frame
for frame_no in range(1, 21):

    frame_data = data[data["frame"] == frame_no]

    for _, person in frame_data.iterrows():

        person_id = int(person["id"])

        center_x = person["x"] + person["width"] / 2
        center_y = person["y"] + person["height"] / 2

        # Create an empty list for a new person
        if person_id not in trajectory:
            trajectory[person_id] = []

        # Store centre coordinates
        trajectory[person_id].append(
            (center_x, center_y)
        )

# Print dictionary
print("\n--- TRAJECTORY DICTIONARY ---")

for person_id, positions in trajectory.items():
    print("Person ID:", person_id)
    print("Positions:", positions)




# 5. Select annotations using frame number
frame_data = gt[gt["frame"] == frame_no]

# 6. Draw bounding boxes
for _, person in frame_data.iterrows():

    if person["mark"] != 1 or person["class"] != 1:
        continue

    x = int(person["x"])
    y = int(person["y"])
    w = int(person["width"])
    h = int(person["height"])

    cv2.rectangle(
        image,
        (x, y),
        (x + w, y + h),
        (0, 255, 0),
        2
    )

    cv2.putText(
        image,
        f'Person {int(person["id"])}',
        (x, y - 5),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.5,
        (0, 255, 0),
        2
    )



# Draw complete trajectory for every person

for person_id, positions in trajectory.items():

    # Connect consecutive centre points
    for i in range(1, len(positions)):

        previous_point = positions[i - 1]
        current_point = positions[i]

        previous_point = (
            int(previous_point[0]),
            int(previous_point[1])
        )

        current_point = (
            int(current_point[0]),
            int(current_point[1])
        )

        cv2.line(
            image,
            previous_point,
            current_point,
            (255, 0, 0),
            2
        )




print("\n--- TOTAL TRAVELLED DISTANCE ---")

for person_id, positions in trajectory.items():

    total_distance = 0

    for i in range(1, len(positions)):

        x1, y1 = positions[i - 1]
        x2, y2 = positions[i]

        distance = math.sqrt(
            (x2 - x1)**2 + (y2 - y1)**2
        )

        total_distance += distance

    print(
        "Person ID:", person_id,
        "| Total Distance:", round(total_distance, 2), "pixels"
    )



# Compare centre points of Frame 1 and Frame 2

frame1 = gt[gt["frame"] == 1]
frame20 = gt[gt["frame"] == 20]

# Keep valid pedestrian annotations
frame1 = frame1[
    (frame1["mark"] == 1) & (frame1["class"] == 1)
]

frame20 = frame20[
    (frame20["mark"] == 1) & (frame20["class"] == 1)
]

# Find common person IDs
common_ids = set(frame1["id"]) & set(frame20["id"])

for person_id in sorted(common_ids):

    p1 = frame1[frame1["id"] == person_id].iloc[0]
    p2 = frame20[frame20["id"] == person_id].iloc[0]

    # Frame 1 centre
    center_x1 = p1["x"] + p1["width"] / 2
    center_y1 = p1["y"] + p1["height"] / 2

    # Frame 2 centre
    center_x2 = p2["x"] + p2["width"] / 2
    center_y2 = p2["y"] + p2["height"] / 2

    print("\nPerson ID:", int(person_id))

    print("Frame 1 centre:", center_x1, center_y1)
    print("Frame 20 centre:", center_x2, center_y2)

    print("Centre movement X:", center_x2 - center_x1)
    print("Centre movement Y:", center_y2 - center_y1)


# Draw centre points and Person IDs

for _, person in frame_data.iterrows():

    if person["mark"] != 1 or person["class"] != 1:
        continue

    x = int(person["x"])
    y = int(person["y"])
    w = int(person["width"])
    h = int(person["height"])

    # Calculate centre
    center_x = int(x + w / 2)
    center_y = int(y + h / 2)

    # Draw centre point
    cv2.circle(
        image,
        (center_x, center_y),
        5,
        (0, 0, 255),
        -1
    )

    # Display Person ID
    cv2.putText(
        image,
        f'ID {int(person["id"])}',
        (center_x + 8, center_y),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.5,
        (0, 0, 255),
        2
    )



# Get valid people from Frame 1 and Frame 2
frame1 = gt[gt["frame"] == 1]
frame2 = gt[gt["frame"] == 2]

frame1 = frame1[(frame1["mark"] == 1) & (frame1["class"] == 1)]
frame2 = frame2[(frame2["mark"] == 1) & (frame2["class"] == 1)]

# Find people present in both frames
common_ids = set(frame1["id"]) & set(frame2["id"])



import math

print("\n--- PERSON MOVEMENT ANALYSIS ---")

for person_id in sorted(common_ids):

    p1 = frame1[frame1["id"] == person_id].iloc[0]
    p20 = frame20[frame20["id"] == person_id].iloc[0]

    x1 = p1["x"] + p1["width"] / 2
    y1 = p1["y"] + p1["height"] / 2

    x20 = p20["x"] + p20["width"] / 2
    y20 = p20["y"] + p20["height"] / 2

    dx = x20 - x1
    dy = y20 - y1

    distance = math.sqrt(dx**2 + dy**2)

    print("Person ID:", person_id)
    print("Total displacement:", round(distance, 2), "pixels")



# Draw movement lines on Frame 2
for person_id in common_ids:

    p1 = frame1[frame1["id"] == person_id].iloc[0]
    p2 = frame2[frame2["id"] == person_id].iloc[0]

    # Centre in Frame 1
    x1 = int(p1["x"] + p1["width"] / 2)
    y1 = int(p1["y"] + p1["height"] / 2)

    # Centre in Frame 2
    x2 = int(p2["x"] + p2["width"] / 2)
    y2 = int(p2["y"] + p2["height"] / 2)


    # Previous centre: blue circle
    cv2.circle(image, (x1, y1), 9, (255, 0, 0), -1)

    # Connect previous and current centre
    cv2.line(image, (x1, y1), (x2, y2), (255, 0, 0), 4)

    # Current centre: red circle
    cv2.circle(image, (x2, y2), 9, (0, 0, 255), -1)


# Get valid pedestrian data from frames 1 to 20
data = gt[
    (gt["frame"] <= 20) &
    (gt["mark"] == 1) &
    (gt["class"] == 1)
]

# Process each Person ID
for person_id in data["id"].unique():

    person_data = data[data["id"] == person_id]
    person_data = person_data.sort_values("frame")

    previous_point = None

    for _, person in person_data.iterrows():

        center_x = int(person["x"] + person["width"] / 2)
        center_y = int(person["y"] + person["height"] / 2)

        current_point = (center_x, center_y)

        if previous_point is not None:
            cv2.line(
                image,
                previous_point,
                current_point,
                (255, 0, 0),
                2
            )

        previous_point = current_point


# 7. Display image
cv2.imshow(f"Ground Truth - Frame {frame_no}", image)
cv2.waitKey(0)
cv2.destroyAllWindows()
