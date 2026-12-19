"""Replay known scenes on K230 with the production Device, accelerator and storage.

Run from /opt/doorbell in a maintenance window with the service stopped.
The mock only supplies camera frames. No network, household settings, voices,
archive files, or gesture triggers are used.
"""

import argparse
import io
import tempfile
import time
import zipfile
from pathlib import Path
from unittest.mock import patch

import cv2

from edge.core import Device


class Finished(Exception):
    pass


class Sequence:
    def __init__(self, path):
        self.empty = cv2.imread(str(path / "020.jpg"))
        self.parcel = cv2.imread(str(path / "000.jpg"))
        self.start = None

    def set(self, *_):
        return True

    def read(self):
        if self.start is None:
            self.start = time.monotonic()
        elapsed = time.monotonic() - self.start
        if elapsed >= 34:
            raise Finished
        return True, (self.parcel if 4 <= elapsed < 18 else self.empty).copy()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("samples", type=Path)
    args = parser.parse_args()
    camera = Sequence(args.samples)
    with (
        tempfile.TemporaryDirectory(dir="/tmp") as root,
        patch.object(cv2, "VideoCapture", return_value=camera),
    ):
        dev = Device(root)
        try:
            dev.run()
        except Finished:
            pass
        print("service", dev.stats["model"], dev.stats["fps"], "fps", flush=True)
        events = []
        for event in dev.store.pending():
            if event["kind"] not in ("parcel", "removed"):
                continue
            events.append(event["kind"])
            assert event["ready"]
            clip = dev.store.read(event["id"], True)
            with zipfile.ZipFile(io.BytesIO(clip)) as z:
                keys = z.namelist()
                duration = int(keys[-1].split("-")[1].split(".")[0])
                print(
                    event["kind"],
                    "t",
                    event["meta"]["uptime"] - int(camera.start),
                    "frames",
                    len(keys),
                    "duration ms",
                    duration,
                )
                assert 100 <= len(keys) <= 160 and duration > 12500 and z.testzip() is None
                assert z.read(keys[0]) != z.read(keys[-1])
        assert events == ["parcel", "removed"], events
        assert dev.store.parcel_status()[0] == 0
        dev.store.db.close()
        print("PASS")


if __name__ == "__main__":
    main()
