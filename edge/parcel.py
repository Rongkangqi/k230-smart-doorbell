"""Parcel detector ABI, shared by desktop evaluation and the K230 runtime."""

import math

INPUT = (1, 3, 192, 256)
OUTPUT = (1, 5, 12, 16)


def in_zone(box, zone, width=640, height=360):
    """Use bottom centre. A carried carton at head height must not trigger a delivery."""
    x, y, w, h = box
    a, b, c, d = zone
    return a * width <= x + w / 2 <= (a + c) * width and b * height <= y + h <= (b + d) * height


def iou(a, b):
    x, y, w, h = a
    p, q, r, s = b
    intersection = max(0, min(x + w, p + r) - max(x, p)) * max(0, min(y + h, q + s) - max(y, q))
    return intersection / max(1, w * h + r * s - intersection)


def decode(head, threshold, width=640, height=360):
    if head.shape != OUTPUT or not 0 < threshold < 1:
        raise ValueError("wrong parcel head or threshold")
    cutoff = math.log(threshold / (1 - threshold))
    candidates = []
    rows, cols = (head[0, 0] >= cutoff).nonzero()
    for idx, i in enumerate(rows):
        j = cols[idx]
        logit, dx, dy, lw, lh = map(float, head[0, :, i, j])
        if not all(map(math.isfinite, (logit, dx, dy, lw, lh))) or max(abs(lw), abs(lh)) > 7:
            continue
        x = (int(j) + 0.5 + dx / 3) * width / 16
        y = (int(i) + 0.5 + dy / 3) * height / 12
        w = width / 4 * math.exp(lw / 2)
        h = height / 3 * math.exp(lh / 2)
        left, top = max(0, round(x - w / 2)), max(0, round(y - h / 2))
        box = [left, top, min(width, round(x + w / 2)) - left, min(height, round(y + h / 2)) - top]
        if min(box[2:]) < 10:
            continue
        candidates.append(
            {"label": "parcel", "score": round(1 / (1 + math.exp(-logit)), 3), "box": box}
        )
    kept = []
    for item in sorted(candidates, key=lambda x: -x["score"]):
        if not any(iou(item["box"], p["box"]) > 0.36 for p in kept):
            kept.append(item)
            if len(kept) == 8:
                break
    return kept


class ParcelDetector:
    def __init__(self, path):
        from .vision import Model

        self.model = Model(path)
        if self.model.shape != INPUT:
            raise ValueError("parcel input signature")

    def detect(self, bgr, threshold):
        import cv2

        rgb = cv2.resize(bgr, (256, 192))[:, :, ::-1]
        return decode(self.model.predict(rgb), threshold, bgr.shape[1], bgr.shape[0])
