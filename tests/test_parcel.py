from cloud.archive import Archive
from edge.parcel import in_zone, iou
from edge.rules import Policy, is_quiet
from edge.store import Store

SCENE = {"motion": False, "dark": False, "stable": True}


def test_floor_contact():
    zone = [0.08, 0.55, 0.84, 0.43]
    assert in_zone([140, 165, 72, 55], zone)
    assert not in_zone([140, 105, 72, 55], zone)
    assert not in_zone([590, 175, 72, 55], zone)
    assert iou([0, 0, 60, 30], [30, 0, 60, 30]) == 1 / 3


def test_occlusion_reminders_and_one_collection():
    rules = Policy()
    events = []
    for i in range(500):
        labels = {"parcel"} if i < 380 and i % 11 else set()
        scene = dict(SCENE, stable=not 380 <= i < 435)
        events += rules.evaluate(i / 5, labels, scene, 15, True, 1)
    assert events == ["parcel", "waiting", "removed"]


def test_reboot_state_and_event_commit(tmp_path):
    store = Store(tmp_path)
    assert store.parcel_status() == (0, 0, 0)
    uid = store.begin("parcel", 180, {}, b"image", (True, 180, False))
    store.db.close()
    store = Store(tmp_path)
    assert store.parcel_status() == (1, 180, 0)
    store.erase(uid)
    assert store.parcel_status() == (1, 180, 0)
    store.set_parcel(False)
    assert store.parcel_status() == (0, 0, 0)


def test_local_quiet_hours():
    s = {"quiet": True, "quiet_start": 22 * 60, "quiet_end": 7 * 60, "utc_offset": 480}
    assert not is_quiet(s, None)
    assert is_quiet(s, 14 * 3600) and is_quiet(s, 22 * 3600)
    assert not is_quiet(s, 23 * 3600)
    s.update(quiet_start=8 * 60, quiet_end=10 * 60)
    assert is_quiet(s, 0) and not is_quiet(s, 2 * 3600)
    s.update(quiet=False)
    assert not is_quiet(s, 0)


def test_archive_filters_and_fresh_alerts(tmp_path):
    ar = Archive(tmp_path / "test.sqlite")
    for i, k in enumerate(["button", "pet", "waiting", "removed"]):
        ar.save({"id": str(i), "kind": k, "ts": i + 10, "meta": {}}, b"x", None)
    ar.pin("2")
    assert [v["kind"] for v in ar.list(group="deliveries")] == ["removed", "waiting"]
    assert [v["kind"] for v in ar.list(group="visitors")] == ["button"]
    assert [v["kind"] for v in ar.list(group="pinned", since=11, until=13)] == ["waiting"]
    assert ar.list(group="pinned", until=12) == []
    assert ar.summary()["latest"] == {"id": "3", "kind": "removed"}
