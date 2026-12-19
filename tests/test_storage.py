from io import BytesIO
from zipfile import ZipFile

import pytest

from cloud.archive import Archive
from cloud.link import Link
from edge.store import Store


def test_power_loss_keeps_cover(tmp_path):
    store = Store(tmp_path)
    uid = store.begin("button", 42, {}, b"frame")
    store.ack(uid)
    assert not store.pending()[0]["ready"]
    store.db.close()
    restored = Store(tmp_path)
    assert restored.pending()[0]["ready"]
    assert restored.read(uid, False) == b"frame"
    with ZipFile(BytesIO(restored.read(uid, True))) as z:
        assert z.read("0000-000000.jpg") == b"frame"
    restored.ack(uid)
    assert not restored.pending()


def test_outbox_evicts_synced_first(tmp_path):
    store = Store(tmp_path, capacity=2)
    ids = []
    for i in range(3):
        uid = store.begin("motion", i, {}, b"cover")
        ids.append(uid)
        store.finish(uid, [(0, b"abc"), (0.5, b"def")])
        if i == 1:
            store.ack(uid)
    assert store.read(ids[1], False) is None
    assert [row["id"] for row in store.pending()] == [ids[0], ids[2]]
    clip = ZipFile(BytesIO(store.read(ids[0], True)))
    assert clip.read("0001-000500.jpg") == b"def"


def test_cursor_and_pins(tmp_path):
    archive = Archive(tmp_path / "home.sqlite")
    for i in range(43):
        archive.save({"id": str(i), "kind": "pet", "ts": i, "meta": {}}, b"jpg", b"zip")
    page = archive.list()
    assert len(page) == 40
    assert len(archive.list(page[-1]["seq"])) == 3
    archive.pin("0")
    archive.prune(maximum=2)
    assert [r["id"] for r in archive.list()] == ["42", "41", "0"]
    archive.erase("41")
    assert archive.removed() == ["41"]
    archive.confirm("41")
    assert not archive.removed()


@pytest.mark.asyncio
async def test_retry_after_lost_ack(tmp_path):
    archive = Archive(tmp_path / "home.sqlite")
    calls = []
    link = object.__new__(Link)
    link.archive = archive

    async def fake(path, data=None):
        calls.append(path)
        if path == "/ack" and calls.count("/ack") == 1:
            raise TimeoutError
        return path.encode()

    link.call = fake
    event = {"id": "a", "kind": "button", "ts": 1, "meta": {}, "ready": False}
    await link.sync(event)
    assert archive.needs("a") == "clip"
    event["ready"] = True
    with pytest.raises(TimeoutError):
        await link.sync(event)
    await link.sync(event)
    assert archive.needs("a") == "done"
    assert calls == ["/photo/a", "/clip/a", "/ack", "/ack"]
    assert len(archive.list()) == 1
    assert archive.blob("a") == b"/photo/a"
