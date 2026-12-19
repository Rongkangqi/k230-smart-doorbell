"""Read annotated public archives directly. Ignore embedded code and weights."""

import hashlib
import json
import xml.etree.ElementTree as ET
from zipfile import ZipFile

import cv2
import numpy as np
from render import H, W, carton, room

# Manually reviewed, zero-based filename order in DataCluster v1.
# Keep open boxes, pizza boxes and ambiguous photos out of the positive set.
TRAIN = {3, 6, 8, 11, 12, 16, 20, 24, 30, 31, 34, 36, 42, 45, 54, 56}
HOLD = {28, 37, 55, 58}
NEGATIVE = {
    1,
    2,
    4,
    9,
    13,
    17,
    18,
    19,
    21,
    22,
    23,
    25,
    26,
    32,
    35,
    38,
    39,
    40,
    41,
    43,
    44,
    48,
    49,
    50,
    52,
    59,
}


def photo(z, name):
    img = cv2.imdecode(np.frombuffer(z.read(name), np.uint8), cv2.IMREAD_REDUCED_COLOR_4)
    if img is None:
        raise ValueError(name)
    return img


def load(root):
    data = {"train": [], "val": [], "test": []}
    with ZipFile(root / "box-dataset.zip") as z:
        for item in sorted(z.namelist()):
            if not item.startswith("BOX/images/"):
                continue
            target = item.replace("/images/", "/label/").rsplit(".", 1)[0] + ".txt"
            if target not in z.namelist():
                continue
            split = item.split("/")[2]
            rects = []
            for line in z.read(target).decode().splitlines():
                k, x, y, w, h = map(float, line.split())
                # 1 is a shipping label, 2 is a rectangular calibration target.
                if k == 0:
                    rects.append([x - w / 2, y - h / 2, x + w / 2, y + h / 2])
            data[split].append((photo(z, item), rects, "mailer"))
    with ZipFile(root / "cardboard-object-detection.zip") as z:
        items = sorted(n for n in z.namelist() if n.endswith(".jpg"))
        if len(items) != 60:
            raise ValueError("expected DataCluster v1")
        for i, item in enumerate(items):
            if i not in TRAIN | HOLD | NEGATIVE:
                continue
            ann = ET.fromstring(z.read(item.replace("_images", "_annotation")[:-4] + ".xml"))
            w, h = [float(ann.findtext("size/" + k)) for k in ("width", "height")]
            boxes = []
            if i not in NEGATIVE:
                for obj in ann.iter("bndbox"):
                    boxes.append(
                        [
                            float(obj.findtext(k)) / (w, h, w, h)[i]
                            for i, k in enumerate(("xmin", "ymin", "xmax", "ymax"))
                        ]
                    )
            split = (
                "test" if i in HOLD or i in {13, 18, 19, 25, 32, 35, 39, 43, 50, 52} else "train"
            )
            data[split].append((photo(z, item), boxes, "carton" if boxes else "other"))
    return data


def augment(r, data):
    img = room(r)
    boxes = []
    u = r.random()
    if u < 0.52:
        src, rects, _ = data[int(r.integers(len(data)))]
        if r.random() < 0.3:
            w, h = W, H
        else:
            h = int(r.uniform(0.32, 1) * H)
            w = int(np.clip(h * src.shape[1] / src.shape[0] * r.uniform(0.68, 1.4), 40, W))
        x, y = r.integers([0, 0], [W - w + 1, H - h + 1])
        img[y : y + h, x : x + w] = cv2.resize(src, (w, h))
        boxes = [[x + a * w, y + b * h, x + c * w, y + d * h] for a, b, c, d in rects]
    elif u < 0.89:
        boxes = [carton(img, r)]
    if r.random() < 0.5:
        img = cv2.flip(img, 1)
        boxes = [[W - c, b, W - a, d] for a, b, c, d in boxes]
    if r.random() < 0.20:
        img = cv2.GaussianBlur(img, (5, 5), r.uniform(0.5, 1.5))
    if r.random() < 0.12:
        img = cv2.cvtColor(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
    else:
        img = cv2.transform(img, np.diag(r.uniform(0.82, 1.18, 3)).astype("float32"))
    img = cv2.convertScaleAbs(img, alpha=r.uniform(0.58, 1.35), beta=r.uniform(-12, 19))
    return img, boxes


def fixture(data, out):
    out.mkdir(exist_ok=True, parents=True)
    meta = {}

    def add(img, boxes, group):
        name = f"{len(meta):03}.jpg"
        success = cv2.imwrite(str(out / name), img, [cv2.IMWRITE_JPEG_QUALITY, 92])
        if not success:
            raise OSError(name)
        meta[name] = {"boxes": boxes, "group": group}

    for split in ("val", "test"):
        for img, b, kind in data[split]:
            # Fit portrait photographs inside a neutral 16:9 camera canvas.
            scale = min(640 / img.shape[1], 360 / img.shape[0])
            w, h = round(img.shape[1] * scale), round(img.shape[0] * scale)
            x, y = (640 - w) // 2, (360 - h) // 2
            frame = np.full((360, 640, 3), 114, np.uint8)
            frame[y : y + h, x : x + w] = cv2.resize(img, (w, h))
            add(
                frame,
                [
                    [x + round(a * w), y + round(t * h), round((c - a) * w), round((d - t) * h)]
                    for a, t, c, d in b
                ],
                split + "-" + kind,
            )
    r = np.random.default_rng(9173)
    for i in range(100):
        img = room(r)
        b = []
        if i < 50:
            x, y, x2, y2 = carton(img, r)
            b = [
                [
                    round(x * 640 / W),
                    round(y * 360 / H),
                    round((x2 - x) * 640 / W),
                    round((y2 - y) * 360 / H),
                ]
            ]
        add(cv2.resize(img, (640, 360)), b, "synthetic")
    (out / "truth.json").write_text(json.dumps(meta))
    print("fixture", len(meta), hashlib.sha256((out / "truth.json").read_bytes()).hexdigest())
