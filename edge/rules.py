"""Pure event policy. All input times are monotonic seconds."""

from .parcel import iou


def is_quiet(settings, epoch):
    if not settings["quiet"] or epoch is None:
        return False
    start, end = settings["quiet_start"], settings["quiet_end"]
    minute = (int(epoch) // 60 + settings["utc_offset"]) % 1440
    return start <= minute < end if start < end else minute >= start or minute < end


class Policy:
    def __init__(self):
        self.since = {}
        self.last = {}
        self.seen = {}
        self.parcel = False
        self.placed_at = None
        self.reminded = False
        self.visitor = float("-inf")
        self.anchor = None
        self.previous = None

    def held(self, kind, value, now, interval):
        if not value:
            self.since.pop(kind, None)
            return False
        return now - self.since.setdefault(kind, now) >= interval

    def evaluate(self, now, labels, scene, linger, dedicated=False, remind=0):
        emitted = []

        def emit(kind, gap):
            if now - self.last.get(kind, float("-inf")) >= gap:
                self.last[kind] = now
                emitted.append(kind)

        if self.previous is not None and now - self.previous > 1.5:
            self.since.clear()
            self.anchor = None
        self.previous = now
        if "person" in labels:
            self.visitor = now
        for kind, present in [
            ("person", "person" in labels),
            ("pet", bool({"cat", "dog"} & labels)),
        ]:
            if present:
                self.seen[kind] = now
            here = now - self.seen.get(kind, float("-inf")) < 1.2
            if self.held(kind, here, now, 0.4) and present:
                emit(kind, 45)
            if kind == "person" and self.held("linger", here, now, linger) and present:
                emit("linger", 120)
        if scene["motion"] and not labels:
            emit("motion", 60)
        if self.held("dark", scene["dark"], now, 12):
            emit("dark", 1800)
        stable = scene["stable"] and not scene["dark"]
        added = (
            ("parcel" in labels)
            if dedicated
            else (scene["calibrated"] and scene["changed"] and 2 < now - self.visitor < 90)
        )
        gone = "parcel" not in labels if dedicated else scene["clear"]
        if (
            dedicated
            and not self.parcel
            and (not stable or now - self.seen.get("parcel", float("-inf")) > 1.2)
        ):
            self.anchor = None
            self.since.pop("added", None)
        if dedicated and added and stable:
            boxes = scene.get("parcel_boxes", [])
            if not self.parcel and boxes:
                if self.anchor is None or not any(iou(box, self.anchor) >= 0.4 for box in boxes):
                    self.anchor = boxes[0]
                    self.since.pop("added", None)
            self.seen["parcel"] = now
        if dedicated:
            # An intermittent miss must not look like a collection.
            added = now - self.seen.get("parcel", float("-inf")) < 0.75
            gone = gone and now - self.seen.get("parcel", float("-inf")) >= 1
        if self.held("added", stable and added and not self.parcel, now, 5) and (
            not dedicated or "parcel" in labels
        ):
            self.placed_at = now
            self.reminded = False
            self.parcel = True
            emit("parcel" if dedicated else "left", 0)
        if self.held("gone", stable and gone and self.parcel, now, 6):
            self.parcel = False
            self.placed_at = None
            self.anchor = None
            emit("removed", 0)
        if self.parcel and stable and added and remind and not self.reminded:
            if self.placed_at is not None and now - self.placed_at >= remind * 60:
                self.reminded = True
                emit("waiting", 0)
        return emitted
