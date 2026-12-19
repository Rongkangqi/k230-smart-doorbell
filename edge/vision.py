"""Camera and accelerator adapter for Kendryte Linux SDK 7db6f7a."""

import sys
from pathlib import Path

import cv2
import nncaseruntime as nn
import numpy as np

ROOT = Path("/root/app")
YOLO = ROOT / "object_detect_yolov8n/yolov8n_320.kmodel"


def nchw(rgb):
    return np.ascontiguousarray(rgb.transpose(2, 0, 1)[None])


class Model:
    def __init__(self, path):
        self.kpu = nn.Interpreter()
        self.kpu.load_model(str(path))
        self.shape = tuple(self.kpu.get_input_shape(0))

    def predict(self, rgb):
        data = nchw(rgb)
        if data.shape != self.shape:
            raise ValueError("unexpected KPU input")
        tensor = nn.RuntimeTensor.from_numpy(data)
        self.kpu.set_input_tensor(0, tensor)
        self.kpu.run()
        return self.kpu.get_output_tensor(0).to_numpy().copy()


class Detector:
    """YOLOv8 NCHW with decoded xywh and class probabilities."""

    def __init__(self, path=YOLO, labels=None):
        self.model = Model(path)
        self.labels = labels or {0: "person", 15: "cat", 16: "dog"}
        self.side = self.model.shape[-1]

    def detect(self, bgr, threshold):
        scale = self.side / max(bgr.shape[:2])
        w, h = (round(x * scale) for x in bgr.shape[1::-1])
        canvas = np.full((self.side, self.side, 3), 114, np.uint8)
        canvas[:h, :w] = cv2.resize(bgr, (w, h))[:, :, ::-1]
        out = self.model.predict(canvas)[0].T
        scores = out[:, 4:]
        ids = scores.argmax(1)
        keep = scores.max(1) >= threshold
        results = []
        for key, name in self.labels.items():
            rows = out[keep & (ids == key)]
            if not len(rows):
                continue
            boxes = rows[:, :4].copy() / scale
            boxes[:, :2] -= boxes[:, 2:] / 2
            conf = rows[:, 4 + key]
            for i in np.asarray(
                cv2.dnn.NMSBoxes(boxes.tolist(), conf.tolist(), threshold, 0.45)
            ).flatten():
                x, y, bw, bh = boxes[i]
                if x + bw / 2 < bgr.shape[1] and y + bh / 2 < bgr.shape[0]:
                    results.append(
                        {
                            "label": name,
                            "score": round(float(conf[i]), 3),
                            "box": [int(v) for v in (x, y, bw, bh)],
                        }
                    )
        return results


class Faces:
    """Use the SDK detector with the matching 320 anchors and 5 landmarks."""

    def __init__(self, path):
        sys.path.insert(0, "/root/py_demo/ai")
        import face_detect as sdk

        sdk.SENSOR_WIDTH, sdk.SENSOR_HEIGHT = 640, 360
        self.detector = sdk.FaceDetection(str(ROOT / "face_detect/face_detection_320.kmodel"), 0.7)
        self.recognizer = Model(path)

    def extract(self, image):
        if image.shape[:2] != (360, 640):
            image = cv2.resize(image, (640, 360))
        rgb = image[:, :, ::-1]
        self.detector.pre_process(nchw(rgb))
        self.detector.inference()
        faces = self.detector.post_process((640, 360))
        if len(faces) != 1 or faces[0]["box"][2] < 42:
            return None
        points = np.array(faces[0]["landmarks"]).reshape(5, 2)
        target = np.array(
            [
                [38.2946, 51.6963],
                [73.5318, 51.5014],
                [56.0252, 71.7366],
                [41.5493, 92.3655],
                [70.7299, 92.2041],
            ]
        )
        # Complex least squares fits rotation + uniform scale + translation.
        src = points[:, 0] + 1j * points[:, 1]
        dst = target[:, 0] + 1j * target[:, 1]
        x = src - src.mean()
        if np.vdot(x, x).real < 1:
            return None
        a = np.vdot(x, dst - dst.mean()) / np.vdot(x, x)
        b = dst.mean() - a * src.mean()
        matrix = np.array([[a.real, -a.imag, b.real], [a.imag, a.real, b.imag]])
        aligned = cv2.warpAffine(rgb, matrix, (112, 112))
        vec = self.recognizer.predict(aligned).flatten()
        return vec / max(float(np.linalg.norm(vec)), 1e-8)


class Scene:
    """Frame differences and fixed floor ROI. A change alone is not a delivery."""

    def __init__(self):
        self.previous = self.empty = None
        self.quiet = 0

    def observe(self, image, occupied, zone):
        gray = cv2.resize(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), (160, 90))
        gray = cv2.GaussianBlur(gray, (5, 5), 0)
        move = 0 if self.previous is None else float((cv2.absdiff(gray, self.previous) > 22).mean())
        self.previous = gray
        x, y, w, h = zone
        floor = gray[int(y * 90) : int((y + h) * 90), int(x * 160) : int((x + w) * 160)].astype(
            np.float32
        )
        self.quiet = 0 if occupied or move > 0.025 else self.quiet + 1
        diff = 0.0
        if self.empty is None:
            if self.quiet >= 10:
                self.empty = floor
        else:
            delta = floor - self.empty
            diff = float((np.abs(delta - np.median(delta)) > 27).mean())
            if self.quiet >= 5 and diff < 0.025:
                self.empty = self.empty * 0.99 + floor * 0.01
        return {
            "motion": move > 0.04,
            "dark": gray.mean() < 16,
            "stable": self.quiet >= 4,
            "changed": 0.055 < diff < 0.55,
            "clear": diff < 0.025,
            "calibrated": self.empty is not None,
            "brightness": round(float(gray.mean()), 1),
        }
