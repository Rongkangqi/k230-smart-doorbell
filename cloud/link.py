"""Reliable edge puller with certificate pinning, bounded I/O and idempotent ACK."""

import asyncio
import json
import logging
import sqlite3
import time

import aiohttp


class Link:
    def __init__(self, cfg, archive):
        self.cfg = cfg
        self.archive = archive
        self.device = {}
        self.online = False
        self.last = 0
        self.pin = aiohttp.Fingerprint(bytes.fromhex(cfg["fingerprint"]))
        self.lock = asyncio.Lock()
        self.session = aiohttp.ClientSession(
            headers={"Authorization": "Bearer " + cfg["secret"]},
            timeout=aiohttp.ClientTimeout(total=9, connect=3),
            auto_decompress=False,
        )

    def open(self, path, payload=None, **kwargs):
        if isinstance(payload, dict):
            payload = json.dumps(payload).encode()
        return self.session.request(
            "GET" if payload is None else "POST",
            self.cfg["endpoint"] + path,
            data=payload,
            ssl=self.pin,
            allow_redirects=False,
            **kwargs,
        )

    async def call(self, path, payload=None):
        async with self.open(path, payload) as r:
            r.raise_for_status()
            if r.status != 200 or r.content_length is None or r.content_length > 20 * 1024**2:
                raise ValueError("invalid device response")
            return await r.read()

    async def sync(self, event):
        uid = event["id"]
        mode = self.archive.needs(uid)
        if mode == "new":
            photo = await self.call("/photo/" + uid)
            self.archive.save(event, photo, None)
        if event["ready"]:
            if mode != "done":
                clip = await self.call("/clip/" + uid)
                self.archive.save(event, None, clip)
            await self.call("/ack", {"id": uid})

    async def watch(self):
        backoff = 1
        next_sync = 0
        while True:
            try:
                if time.monotonic() >= next_sync or not self.online:
                    await self.call("/sync", {"epoch": int(time.time())})
                    next_sync = time.monotonic() + 60
                    self.archive.prune()
                async with self.lock:
                    for uid in self.archive.removed():
                        await self.call("/erase", {"id": uid})
                        self.archive.confirm(uid)
                    state = json.loads(await self.call("/state"))
                    self.device = state["device"]
                    self.last = int(time.time())
                    self.online = True
                    for event in state["events"]:
                        await self.sync(event)
                backoff = 1
                await asyncio.sleep(0.8)
            except (
                aiohttp.ClientError,
                OSError,
                sqlite3.Error,
                ValueError,
                KeyError,
                TypeError,
            ) as e:
                if self.online or backoff == 1:
                    logging.getLogger(__name__).warning(
                        "Edge sync interrupted (%s)", type(e).__name__
                    )
                self.online = False
                await asyncio.sleep(backoff)
                backoff = min(12, backoff * 2)
