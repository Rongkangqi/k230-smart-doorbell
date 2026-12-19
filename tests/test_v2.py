import asyncio
import hashlib
from pathlib import Path

import pytest

from cloud import phrases
from edge.rules import Policy


def test_bundled_model():
    directory = Path(__file__).resolve().parents[1] / "firmware/models"
    assert (
        hashlib.sha256((directory / "parcel.kmodel").read_bytes()).hexdigest()
        == (directory / "parcel.sha256").read_text().split()[0]
    )


@pytest.mark.asyncio
async def test_reply_stops_on_privacy(monkeypatch):
    sent = []

    async def write(path, data):
        sent.append((path, len(data)))

    async def no_sleep(_):
        return None

    monkeypatch.setattr(asyncio, "sleep", no_sleep)
    assert not await phrases.send(bytes(2560 * 3), write, lambda: len(sent) < 1)
    assert sent == [("/speak", 2560)]


def test_only_builtin_phrases_allowed():
    with pytest.raises(ValueError):
        phrases.synthesize("anything else")


def test_moving_parcel_and_gaps():
    rule = Policy()
    events = []
    for t in range(60):
        scene = {
            "motion": False,
            "dark": False,
            "stable": True,
            "parcel_boxes": [[100 if t % 2 else 350, 200, 100, 100]],
        }
        events.extend(rule.evaluate(t / 5, {"parcel"}, scene, 10, True))
    assert not events
    assert not rule.evaluate(25, {"parcel"}, scene, 10, True)
    for t in range(1, 30):
        events.extend(rule.evaluate(25 + t / 5, {"parcel"}, scene, 10, True))
    assert events == ["parcel"]
    for t in range(40, 62):
        assert not rule.evaluate(t, set(), dict(scene, dark=True), 10, True) or rule.parcel
    assert rule.parcel
