"""Hardware acceptance with the two local test images in the SDK."""

import io
import tempfile
import zipfile

import cv2
import numpy as np

from edge.core import DEFAULTS, validate
from edge.store import Store
from edge.vision import ROOT, Detector, Faces, Scene


def main():
    validate(DEFAULTS)
    try:
        validate({"mask": [0.8, 0, 0.9, 0.5]})
    except ValueError:
        pass
    else:
        raise AssertionError("invalid mask accepted")
    detector = Detector()
    results = detector.detect(cv2.imread(str(ROOT / "object_detect_yolov8n/bus.jpg")), 0.35)
    assert sum(r["label"] == "person" for r in results) >= 2
    print("person detections", len(results))
    model = Faces(ROOT / "face_detect/face_recognition.kmodel")
    scene = cv2.resize(cv2.imread(str(ROOT / "face_detect/test.jpg")), (640, 360))
    assert model.extract(scene) is None
    single = cv2.resize(scene[27:102, 360:493], (640, 360))
    a = model.extract(single)
    b = model.extract(single)
    assert a.shape == (512,) and float(a @ b) > 0.99
    print("single face embedding", a.shape, "repeat cosine", float(a @ b))
    floor = Scene()
    frame = np.full((360, 640, 3), 100, np.uint8)
    zone = DEFAULTS["zone"]

    def observe():
        for _ in range(12):
            result = floor.observe(frame, False, zone)
        return result

    assert observe()["calibrated"]
    frame[230:306, 185:314] = 200
    assert observe()["changed"]
    frame[:] = 100
    assert observe()["clear"]
    print("ROI change and return verified")
    with tempfile.TemporaryDirectory(dir="/tmp") as path:
        store = Store(path)
        uid = store.begin("test", 0, {}, b"covered")
        store.db.close()
        store = Store(path)
        clip = store.read(uid, True)
        with zipfile.ZipFile(io.BytesIO(clip)) as archive:
            assert archive.read(archive.namelist()[0]) == b"covered"
        store.db.close()
    print("outbox recovery verified")


if __name__ == "__main__":
    main()
