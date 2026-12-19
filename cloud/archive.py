"""Single-household archive. Called only on the event-loop thread."""

import json
import sqlite3
import time


class Archive:
    def __init__(self, file):
        self.db = sqlite3.connect(file)
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA secure_delete=ON;
        CREATE TABLE IF NOT EXISTS events(
            id TEXT PRIMARY KEY, ts INTEGER, kind TEXT, details TEXT, cover BLOB, clip BLOB,
            pinned INTEGER NOT NULL DEFAULT 0, received INTEGER);
        CREATE INDEX IF NOT EXISTS newest ON events(received DESC);
        CREATE TABLE IF NOT EXISTS removed(id TEXT PRIMARY KEY);
        """)

    def needs(self, uid):
        row = self.db.execute("SELECT clip IS NOT NULL FROM events WHERE id=?", (uid,)).fetchone()
        return "new" if not row else "done" if row[0] else "clip"

    def save(self, event, cover, clip):
        with self.db:
            self.db.execute(
                """INSERT INTO events(id,ts,kind,details,cover,clip,received)
              VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET clip=coalesce(excluded.clip,events.clip)""",
                (
                    event["id"],
                    event["ts"],
                    event["kind"],
                    json.dumps(event["meta"]),
                    cover,
                    clip,
                    int(time.time()),
                ),
            )

    def summary(self):
        now = int(time.time())
        rows = self.db.execute(
            "SELECT kind,count(*) FROM events WHERE received>=? GROUP BY kind", (now - 86400,)
        )
        latest = self.db.execute(
            "SELECT id,kind FROM events ORDER BY rowid DESC LIMIT 1"
        ).fetchone()
        return {
            "day": dict(rows),
            "latest": {"id": latest[0], "kind": latest[1]} if latest else None,
        }

    def list(self, before=0, kind="", group="", since=0, until=0):
        if group not in ("", "deliveries", "visitors", "pinned"):
            raise ValueError("unknown group")
        if not all(0 <= v < 2**63 for v in (before, since, until)) or (until and until <= since):
            raise ValueError("invalid range")
        result = []
        for seq, uid, ts, k, meta, pin, ready, photo, received in self.db.execute(
            """
            SELECT rowid,id,ts,kind,details,pinned,clip IS NOT NULL,length(cover)>0,received
            FROM events WHERE (?=0 OR rowid<?) AND (?='' OR kind=?)
            AND (?='' OR (?='pinned' AND pinned=1)
                   OR (?='deliveries' AND kind IN ('left','parcel','removed','waiting'))
                   OR (?='visitors' AND kind IN ('button','person','known','linger')))
              AND coalesce(nullif(ts,0),received)>=?
              AND (?=0 OR coalesce(nullif(ts,0),received)<?)
              ORDER BY rowid DESC LIMIT 40""",
            (before, before, kind, kind, group, group, group, group, since, until, until),
        ):
            result.append(
                {
                    "seq": seq,
                    "id": uid,
                    "ts": ts,
                    "kind": k,
                    "meta": json.loads(meta),
                    "pin": bool(pin),
                    "ready": bool(ready),
                    "photo": bool(photo),
                    "received": received,
                }
            )
        return result

    def blob(self, uid, clip=False):
        row = self.db.execute(
            "SELECT " + ("clip" if clip else "cover") + " FROM events WHERE id=?",
            (uid,),
        ).fetchone()
        return row[0] if row else None

    def pin(self, uid):
        with self.db:
            self.db.execute("UPDATE events SET pinned=1-pinned WHERE id=?", (uid,))

    def erase(self, uid):
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO removed SELECT id FROM events WHERE id=?", (uid,)
            )
            self.db.execute("DELETE FROM events WHERE id=?", (uid,))

    def removed(self):
        return [r[0] for r in self.db.execute("SELECT id FROM removed")]

    def confirm(self, uid):
        with self.db:
            self.db.execute("DELETE FROM removed WHERE id=?", (uid,))

    def prune(self, days=30, maximum=2000):
        with self.db:
            self.db.execute(
                "DELETE FROM events WHERE pinned=0 AND received<?",
                (int(time.time()) - days * 86400,),
            )
            self.db.execute(
                "DELETE FROM events WHERE rowid IN (SELECT rowid FROM events WHERE pinned=0 ORDER BY rowid DESC LIMIT -1 OFFSET ?)",
                (maximum,),
            )
