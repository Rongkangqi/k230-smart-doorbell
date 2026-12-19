"""Same JPEG inputs, decoder and one-to-one scoring on the host and board."""

import argparse
import json
import time
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np

from edge.parcel import ParcelDetector, decode, iou


def desktop(path):
    import torch
    from train import model

    net = model(path.parent.parent / "resnet18.pth")
    net.load_state_dict(torch.load(path, map_location="cpu"))
    net.eval()
    torch.set_num_threads(2)

    @torch.no_grad()
    def detect(im, threshold):
        rgb = cv2.resize(im, (256, 192))[:, :, ::-1]
        x = (rgb.astype(np.float32) - [123.675, 116.28, 103.53]) / [58.395, 57.12, 57.375]
        raw = net(torch.from_numpy(x.transpose(2, 0, 1)[None]).float()).numpy()
        return decode(raw, threshold)

    return detect


def score(meta, predictions, threshold):
    counts = defaultdict(lambda: [0] * 7)
    for name, item in meta.items():
        boxes = item["boxes"].copy()
        detections = [r for r in predictions[name] if r["score"] >= threshold]
        hits = 0
        for det in detections:
            best = max(boxes, key=lambda b: iou(b, det["box"]), default=None)
            if best and iou(best, det["box"]) >= 0.5:
                hits += 1
                boxes.remove(best)
        c = counts[item["group"]]
        c[0] += hits
        c[1] += len(detections) - hits
        c[2] += len(boxes)
        c[3] += int(bool(item["boxes"]) and bool(detections))
        c[4] += int(bool(item["boxes"]))
        c[5] += int(not item["boxes"] and bool(detections))
        c[6] += int(not item["boxes"])
    return dict(counts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("samples", type=Path)
    ap.add_argument("model", type=Path)
    ap.add_argument("--save", type=Path)
    args = ap.parse_args()
    cv2.setNumThreads(1)
    detect = (
        desktop(args.model) if args.model.suffix == ".pth" else ParcelDetector(args.model).detect
    )
    meta = json.loads((args.samples / "truth.json").read_text())
    results = {}
    elapsed = []
    for name in meta:
        im = cv2.imread(str(args.samples / name))
        if im.shape != (360, 640, 3):
            raise ValueError(name)
        start = time.monotonic()
        results[name] = detect(im, 0.12)
        elapsed.append((time.monotonic() - start) * 1000)
    print("frames, median/p95 ms", len(results), np.percentile(elapsed, [50, 95]).round(2))
    print("per group: TP FP FN | positive frames detected/total | negative frames alerted/total")
    for t in (0.35, 0.45, 0.55, 0.65, 0.75):
        print(t, json.dumps(score(meta, results, t), separators=(",", ":")))
    if args.save:
        args.save.write_text(json.dumps(results))


if __name__ == "__main__":
    main()
