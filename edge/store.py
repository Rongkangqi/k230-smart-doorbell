"""Durable outbox. The event cover commits before post-roll starts."""

import io
import json
import secrets
import sqlite3
import threading
import zipfile
from pathlib import Path


class Store:
    def __init__(self, directory, capacity=400, budget=512 * 1024**2):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(Path(directory) / "edge.sqlite", check_same_thread=False)
        self.capacity, self.budget = capacity, budget
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA synchronous=FULL;
            PRAGMA secure_delete=ON;
            CREATE TABLE IF NOT EXISTS events(
                id TEXT PRIMARY KEY, kind TEXT, ts INTEGER, meta TEXT,
                photo BLOB, clip BLOB, ready INTEGER DEFAULT 0, sent INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS watch(id INTEGER PRIMARY KEY, occupied INTEGER, placed INTEGER, reminded INTEGER);
            CREATE TABLE IF NOT EXISTS faces(name TEXT PRIMARY KEY, feature BLOB);
        """)
        unfinished = self.db.execute("SELECT id,photo FROM events WHERE ready=0").fetchall()
        for uid, cover in unfinished:
            self.finish(uid, [(0, cover)] if cover else [])

    def parcel_status(self):
        with self.lock:
            return self.db.execute(
                "SELECT occupied,placed,reminded FROM watch WHERE id=1"
            ).fetchone() or (0, 0, 0)

    def set_parcel(self, occupied, placed=0, reminded=False):
        with self.lock, self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO watch VALUES (1,?,?,?)", (occupied, placed, reminded)
            )

    def begin(self, kind, ts, meta, photo, watch=None):
        uid = secrets.token_hex(16)
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO events(id,kind,ts,meta,photo) VALUES(?,?,?,?,?)",
                (uid, kind, ts, json.dumps(meta), photo),
            )
            if watch is not None:
                self.db.execute("INSERT OR REPLACE INTO watch VALUES (1,?,?,?)", watch)
        return uid

    def finish(self, uid, frames):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            for i, (t, jpeg) in enumerate(frames):
                # The board may boot without an RTC. Avoid ZIP's pre-1980 failure.
                name = f"{i:04d}-{int((t - frames[0][0]) * 1000):06d}.jpg"
                archive.writestr(zipfile.ZipInfo(name), jpeg)
        with self.lock, self.db:
            self.db.execute("UPDATE events SET clip=?,ready=1 WHERE id=?", (buf.getvalue(), uid))
            while True:
                count, size = self.db.execute(
                    "SELECT count(*),sum(length(clip)+length(photo)) FROM events WHERE ready=1"
                ).fetchone()
                if count <= self.capacity and (size or 0) <= self.budget:
                    break
                self.db.execute(
                    "DELETE FROM events WHERE rowid=(SELECT rowid FROM events WHERE ready=1 ORDER BY sent DESC,rowid LIMIT 1)"
                )

    def pending(self):
        with self.lock:
            rows = self.db.execute(
                "SELECT id,kind,ts,meta,ready FROM events WHERE sent=0 ORDER BY rowid LIMIT 8"
            )
            return [
                {"id": k, "kind": kind, "ts": t, "meta": json.loads(meta), "ready": bool(done)}
                for k, kind, t, meta, done in rows
            ]

    def read(self, uid, clip):
        with self.lock:
            row = self.db.execute(
                "SELECT " + ("clip" if clip else "photo") + " FROM events WHERE id=?",
                (uid,),
            ).fetchone()
            return row[0] if row else None

    def ack(self, uid):
        with self.lock, self.db:
            self.db.execute("UPDATE events SET sent=1 WHERE id=? AND ready=1", (uid,))

    def erase(self, uid):
        with self.lock, self.db:
            self.db.execute("DELETE FROM events WHERE id=?", (uid,))

    def faces(self):
        with self.lock:
            return dict(self.db.execute("SELECT name,feature FROM faces"))

    def change_face(self, name, data=None):
        with self.lock, self.db:
            if data is None:
                self.db.execute("DELETE FROM faces WHERE name=?", (name,))
            else:
                self.db.execute("INSERT OR REPLACE INTO faces VALUES(?,?)", (name, data))
