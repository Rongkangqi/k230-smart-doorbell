"""Procedural training scenes with a projected carton, tape and waybill.

No customer imagery or externally generated images enter this generator.
"""

import cv2
import numpy as np

W, H = 256, 192


def room(r):
    # Vary background illumination, seams, door frames, rugs and low-frequency texture.
    w, h = W, H
    a = r.uniform(40, 185)
    base = np.clip(a + r.normal(0, 16, 3), 10, 230)
    light = cv2.resize(r.uniform(-46, 46, (3, 4)).astype(np.float32), (w, h))
    noise = cv2.resize(r.normal(0, 9, (48, 64)).astype(np.float32), (w, h))
    img = (base + (light + noise)[:, :, None]).clip(0, 255).astype("uint8")
    for _ in range(r.integers(2, 12)):
        x, y = r.integers([-100, -100], [w, h])
        color = (base + r.normal(0, 38, 3)).clip(0, 255).tolist()
        cv2.rectangle(
            img,
            (x, y),
            (x + r.integers(5, 170), y + r.integers(5, 220)),
            color,
            int(r.choice([-1, -1, 1, 3])),
        )
    if r.random() < 0.65:
        for _ in range(3):
            p = tuple(r.integers([0, 0], [w, h]))
            cv2.ellipse(
                img,
                p,
                tuple(r.integers(2, 35, 2)),
                int(r.integers(180)),
                0,
                360,
                r.uniform(15, 210, 3).tolist(),
                -1,
            )
    return img


def carton(img, r):
    # Parallel projection onto the floor. The two sides share the front edge.
    width = r.uniform(34, 145)
    left = width * r.uniform(0.18, 0.82)
    right = width - left
    slope = r.uniform(0.11, 0.63)
    depth = width * r.uniform(0.1, 0.60)
    height = depth + width * slope
    x = r.uniform(2, W - width - 2)
    y = r.uniform(2, H - height - 2)
    a = np.array([x + left, y + width * slope])
    b = a - [left, slope * left]
    c = a + [right, -slope * right]
    d = b + c - a
    translate = [0, depth]
    tan = r.uniform(100, 212)
    base = np.array([tan * 0.61, tan * 0.82, tan]) + r.normal(0, 9, 3)
    if r.random() < 0.2:
        base[:] = tan
    shade = img.copy()
    cv2.ellipse(
        shade,
        (round(x + width / 2), round(y + height * 0.83)),
        (round(width * 0.63), round(height * 0.26)),
        0,
        0,
        360,
        (0, 0, 0),
        -1,
    )
    img[:] = cv2.addWeighted(img, 0.64, cv2.GaussianBlur(shade, (13, 13), 3), 0.36, 0)
    for i, quad in enumerate(
        ([b, d, c, a], [b, a, a + translate, b + translate], [a, c, c + translate, a + translate])
    ):
        points = np.float32(quad)
        color = (base * (r.uniform(0.92, 1.32) if not i else r.uniform(0.47, 0.99))).clip(0, 252)
        cv2.fillConvexPoly(img, np.int32(points), color.tolist(), cv2.LINE_AA)

        def mark(x1, y1, x2, y2, col, points=points):
            offsets = np.float32([[x1, y1], [x2, y1], [x2, y2], [x1, y2]])
            points2 = offsets @ np.array([points[1] - points[0], points[3] - points[0]]) + points[0]
            cv2.fillConvexPoly(img, np.int32(points2), np.clip(col, 0, 255).tolist(), cv2.LINE_AA)

        if r.random() < 0.8:
            mark(0.43, 0, 0.57, 1 if not i else 0.26, color + r.uniform(-55, 40))
        if r.random() < (0.75 if not i else 0.22):
            mark(0.12, 0.16, 0.65, 0.74, np.full(3, r.uniform(195, 250)))
            for j in range(6):
                mark(0.16 + j * 0.06, 0.22, 0.17 + j * 0.06, 0.41, np.full(3, r.uniform(10, 90)))
            mark(0.18, 0.53, 0.51, 0.55, np.full(3, 70))
        elif r.random() < 0.3:
            mark(0.21, 0.42, 0.77, 0.47, r.uniform(10, 160, 3))
    # The far corner can extend above the two side corners.
    ymin = min(b[1], c[1], d[1])
    return [x, ymin, x + width, a[1] + depth]
