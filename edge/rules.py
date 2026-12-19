"""Pure event policy. All input times are monotonic seconds."""


class Policy:
    def __init__(self):
        self.since = {}
        self.last = {}
        self.seen = {}
        self.parcel = False
        self.visitor = float("-inf")

    def held(self, kind, value, now, interval):
        if not value:
            self.since.pop(kind, None)
            return False
        return now - self.since.setdefault(kind, now) >= interval

    def evaluate(self, now, labels, scene, linger, dedicated=False):
        emitted = []

        def emit(kind, gap):
            if now - self.last.get(kind, float("-inf")) >= gap:
                self.last[kind] = now
                emitted.append(kind)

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
        if self.held("added", stable and added and not self.parcel, now, 5):
            self.parcel = True
            emit("parcel" if dedicated else "left", 0)
        if self.held("gone", stable and gone and self.parcel, now, 6):
            self.parcel = False
            emit("removed", 0)
        return emitted
