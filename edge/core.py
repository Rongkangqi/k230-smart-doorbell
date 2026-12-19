"""Device use cases. No network dependencies in the capture loop."""

import json
import logging
import os
import queue
import shutil
import subprocess
import threading
import time
from collections import deque
from pathlib import Path

import cv2
import numpy as np

from .audio import Audio
from .rules import Policy
from .store import Store
from .vision import ROOT, Detector, Faces, Scene

DEFAULTS = {
    "armed": True,
    "muted": False,
    "privacy": False,
    "threshold": 0.42,
    "linger": 15,
    "zone": [0.08, 0.55, 0.84, 0.43],
    "mask": None,
    "face": False,
}


def validate(patch):
    if not isinstance(patch, dict) or patch.keys() - DEFAULTS.keys():
        raise ValueError("unknown setting")
    for k, v in patch.items():
        if k in ("zone", "mask"):
            if k == "mask" and v is None:
                continue
            if (
                not isinstance(v, list)
                or len(v) != 4
                or any(type(i) not in (int, float) or not 0 <= i <= 1 for i in v)
            ):
                raise ValueError("rectangle")
            x, y, w, h = v
            if min(w, h) < 0.05 or x + w > 1.000001 or y + h > 1.000001:
                raise ValueError("rectangle bounds")
        elif k == "threshold":
            if type(v) not in (int, float) or not 0.15 <= v <= 0.95:
                raise ValueError("threshold")
        elif k == "linger":
            if type(v) is not int or not 3 <= v <= 300:
                raise ValueError("linger")
        elif type(v) is not bool:
            raise ValueError("boolean")


class Device:
    def __init__(self, path):
        self.path = Path(path)
        self.path.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.store = Store(self.path)
        self.audio = Audio()
        self.config = self.path / "settings.json"
        self.settings = DEFAULTS.copy()
        if self.config.exists():
            self.settings.update(json.loads(self.config.read_text()))
        validate(self.settings)
        self.lock = threading.RLock()
        self.key = "starting"
        self.deadline = time.monotonic()
        self.frame = None
        self.image = None
        self.frames = deque(maxlen=100)
        self.pending = {}
        self.actions = queue.Queue(8)
        self.stats = {}
        self.face_engine = None
        self.offset = None
        self.camera_ok = False
        self.sensor_last = {}
        self.known_at = -100
        self.ring_at = -10
        self.mic = threading.Lock()

    def configure(self, patch):
        validate(patch)
        with self.lock:
            new = {**self.settings, **patch}
            tmp = self.config.with_suffix(".new")
            with tmp.open("w") as f:
                json.dump(new, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.config)
            parent = os.open(self.path, os.O_RDONLY)
            try:
                os.fsync(parent)
            finally:
                os.close(parent)
            self.settings = new
            self.frames.clear()
            self.frame = self.image = None
            self.stats = {}

    def status(self):
        return {
            "settings": self.settings,
            "stats": self.stats,
            "button": self.key,
            "camera": self.camera_ok,
            "version": "0.1.0",
            "free_mb": shutil.disk_usage(self.path).free // 1048576,
            "faces": list(self.store.faces()),
            "recording": len(self.pending),
            "age": round(time.monotonic() - self.deadline, 2),
        }

    def keys(self, pin="14", kind="button", edge="press"):
        while True:
            with subprocess.Popen(
                ["/usr/bin/bell-key", pin], stdout=subprocess.PIPE, text=True
            ) as proc:
                for line in proc.stdout:
                    state = line.strip()
                    if kind == "button":
                        self.key = state
                        if state == edge:
                            self.ring("button")
                    elif state == edge and self.settings["armed"]:
                        now = time.monotonic()
                        with self.lock:
                            if now - self.sensor_last.get(kind, -60) >= 20:
                                self.record(kind, now)
                                self.sensor_last[kind] = now
            if kind == "button":
                self.key = "fault"
            time.sleep(5)

    def ring(self, source):
        now = time.monotonic()
        with self.lock:
            if now - self.ring_at < 2:
                return False
            self.ring_at = now
            if not self.settings["muted"]:
                threading.Thread(target=self.audio.bell, daemon=True).start()
            self.record(source, now)
            return True

    def record(self, kind, now):
        meta = {
            "detections": self.stats.get("detections", []),
            "visitor": self.stats.get("visitor"),
            "uptime": int(now),
            "clock_synced": self.offset is not None,
        }
        uid = self.store.begin(
            kind, int(now + self.offset) if self.offset is not None else 0, meta, self.frame or b""
        )
        if self.frame and not self.settings["privacy"]:
            self.pending[uid] = (now + 4, list(self.frames))
        else:
            self.store.finish(uid, [])

    def identify(self, image, enroll=None):
        if self.face_engine is None:
            self.face_engine = Faces(ROOT / "face_detect/face_recognition.kmodel")
        vec = self.face_engine.extract(image)
        if vec is None:
            if enroll:
                raise ValueError("single face required")
            return None
        if enroll:
            self.store.change_face(enroll, vec.astype("<f4").tobytes())
            return enroll
        scores = [
            (float(vec @ np.frombuffer(data, "<f4")), name)
            for name, data in self.store.faces().items()
        ]
        score, name = max(scores, default=(-1, None))
        return name if score >= 0.55 else None

    def handle_enrollment(self):
        try:
            name, reply = self.actions.get_nowait()
        except queue.Empty:
            return
        try:
            if not self.settings["face"] or self.image is None:
                raise ValueError("face disabled")
            reply.put(self.identify(self.image, name))
        except Exception:
            logging.getLogger(__name__).info("No usable feature for enrollment")
            reply.put(None)

    def run(self):
        cv2.setNumThreads(1)
        detector = Detector()
        parcel_path = self.path / "parcel.kmodel"
        parcel = Detector(parcel_path, {0: "parcel"}) if parcel_path.exists() else None
        camera = None
        current = None
        frames = 0
        start = time.monotonic()
        fps = 0
        while True:
            now = time.monotonic()
            with self.lock:
                self.deadline = now
                for uid, (end, clip) in list(self.pending.items()):
                    if now >= end or current is not self.settings:
                        self.store.finish(uid, clip)
                        del self.pending[uid]
                if current is not self.settings:
                    current = self.settings
                    rules, scene = Policy(), Scene()
                    labels = set()
                    detection = []
                    visitor = None
                    last_ai = last_face = 0
                self.handle_enrollment()
            if current["privacy"]:
                self.camera_ok = False
                if camera:
                    camera.release()
                    camera = None
                time.sleep(0.15)
                continue
            if camera is None:
                camera = cv2.VideoCapture(1)
                camera.set(3, 640)
                camera.set(4, 360)
            ok, image = camera.read()
            if not ok or image.shape[:2] != (360, 640):
                self.camera_ok = False
                camera.release()
                camera = None
                with self.lock:
                    self.frame = self.image = None
                    self.frames.clear()
                    self.stats = {}
                time.sleep(1)
                continue
            self.camera_ok = True
            if current["mask"]:
                x, y, w, h = current["mask"]
                image[int(y * 360) : int((y + h) * 360), int(x * 640) : int((x + w) * 640)] = 0
            kinds = []
            if current["armed"] and now - last_ai >= 0.19:
                last_ai = now
                detection = detector.detect(image, current["threshold"])
                if parcel:
                    detection.extend(parcel.detect(image, current["threshold"]))
                labels = {item["label"] for item in detection}
                state = scene.observe(
                    image, bool(labels & {"person", "cat", "dog"}), current["zone"]
                )
                kinds = rules.evaluate(now, labels, state, current["linger"], bool(parcel))
                if not current["face"] or "person" not in labels:
                    visitor = None
                elif now - last_face > 2 and self.store.faces():
                    visitor = self.identify(image)
                    last_face = now
                    if visitor and now - self.known_at > 60:
                        kinds.append("known")
                        self.known_at = now
            jpeg = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 78])[1].tobytes()
            frames += 1
            if now - start >= 2:
                fps = round(frames / (now - start), 1)
                frames = 0
                start = now
            with self.lock:
                if current is not self.settings:
                    continue
                self.image, self.frame = image, jpeg
                self.stats = {
                    "detections": detection,
                    "visitor": visitor,
                    "fps": fps,
                    "parcel": rules.parcel,
                    "model": "custom" if parcel else "floor",
                    "calibrated": scene.empty is not None,
                    "framesize": len(jpeg),
                }
                while self.frames and now - self.frames[0][0] > 2:
                    self.frames.popleft()
                self.frames.append((now, jpeg))
                for _, clip in self.pending.values():
                    clip.append((now, jpeg))
                for kind in kinds:
                    self.record(kind, now)
            time.sleep(max(0, 0.10 - (time.monotonic() - now)))
