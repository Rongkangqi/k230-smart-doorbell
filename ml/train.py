"""Train a one-class detector. The exported head has no NMS or dynamic shapes."""

import argparse
import hashlib
from pathlib import Path

import cv2
import numpy as np
import torch
import torchvision
from dataset import augment, fixture, load
from render import H, W
from torch import nn
from torch.nn import functional as F


def model(checkpoint):
    if (
        hashlib.sha256(checkpoint.read_bytes()).hexdigest()
        != "f37072fd47e89c5e827621c5baffa7500819f7896bbacec160b1a16c560e07ec"
    ):
        raise ValueError("unexpected torchvision weights")
    base = torchvision.models.resnet18(weights=None)
    base.load_state_dict(torch.load(checkpoint, map_location="cpu"))
    head = nn.Sequential(
        nn.Conv2d(256, 128, 3, padding=1, bias=False),
        nn.BatchNorm2d(128),
        nn.ReLU(),
        nn.Conv2d(128, 64, 3, padding=1, bias=False),
        nn.BatchNorm2d(64),
        nn.ReLU(),
        nn.Conv2d(64, 5, 1),
    )
    nn.init.constant_(head[-1].bias, 0)
    head[-1].bias.data[0] = -3.0
    return nn.Sequential(*list(base.children())[:7], head)


def targets(boxes):
    t = np.zeros((5, H // 16, W // 16), np.float32)
    for a, b, c, d in boxes:
        if min(c - a, d - b) < 9:
            continue
        x, y = (a + c) / 32, (b + d) / 32
        for i in range(max(int(y) - 1, 0), min(int(y) + 2, H // 16)):
            for j in range(max(int(x) - 1, 0), min(int(x) + 2, W // 16)):
                dx, dy = x - j - 0.5, y - i - 0.5
                if max(abs(dx), abs(dy)) > 0.81:
                    continue
                if t[0, i, j] and np.hypot(dx, dy) * 3 > np.hypot(*t[1:3, i, j]):
                    continue
                t[:, i, j] = [1, dx * 3, dy * 3, np.log((c - a) / 64) * 2, np.log((d - b) / 64) * 2]
    return t


def loss(pred, t):
    pos = t[:, 0]
    score = pred[:, 0]
    obj = (
        F.binary_cross_entropy_with_logits(score, pos, reduction="none")
        * (score.sigmoid() - pos).square()
    )
    reg = F.smooth_l1_loss(pred[:, 1:], t[:, 1:], reduction="none", beta=0.5)
    return (obj.sum() + 0.55 * (reg.sum(1) * pos).sum()) / pos.sum().clamp_min(1)


def export(net, out):
    net.eval()
    torch.onnx.export(
        net,
        torch.zeros((1, 3, H, W), device="cuda"),
        str(out / "parcel.onnx"),
        opset_version=11,
        input_names=["rgb"],
        output_names=["head"],
        do_constant_folding=True,
    )
    torch.save(net.state_dict(), out / "parcel.pth")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("data", type=Path)
    ap.add_argument("weights", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--epochs", type=int, default=22)
    args = ap.parse_args()
    cv2.setNumThreads(1)
    torch.manual_seed(237)
    rng = np.random.default_rng(237)
    args.out.mkdir(parents=True, exist_ok=True)
    net = model(args.weights).cuda()
    export(net, args.out)
    data = load(args.data)
    print({k: len(v) for k, v in data.items()}, flush=True)
    fixture(data, args.out / "samples")
    train = data["train"]
    opt = torch.optim.AdamW(
        [
            {"params": net[:5].parameters(), "lr": 0.000025},
            {"params": net[5:7].parameters(), "lr": 0.00011},
            {"params": net[7].parameters(), "lr": 0.0015},
        ],
        weight_decay=0.01,
    )
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(opt, args.epochs)
    mean = torch.tensor([0.485, 0.456, 0.406], device="cuda")[None, :, None, None]
    std = torch.tensor([0.229, 0.224, 0.225], device="cuda")[None, :, None, None]
    for epoch in range(args.epochs):
        net.train()
        net[:5].eval()
        total = 0.0
        for batch in range(48):
            images = []
            labels = []
            for _ in range(32):
                image, boxes = augment(rng, train)
                images.append(image[:, :, ::-1].transpose(2, 0, 1))
                labels.append(targets(boxes))
            x = np.stack(images)
            if not epoch and not batch:
                np.save(args.out / "calibration.npy", x)
            x = torch.from_numpy(x).cuda().float() / 255
            y = torch.from_numpy(np.stack(labels)).cuda()
            opt.zero_grad(set_to_none=True)
            pred = net((x - mean) / std)
            cost = loss(pred, y)
            cost.backward()
            nn.utils.clip_grad_norm_(net.parameters(), 8)
            opt.step()
            total += cost.item()
        scheduler.step()
        print("epoch", epoch + 1, "loss", round(total / 48, 4), flush=True)
    export(net, args.out)


if __name__ == "__main__":
    main()
