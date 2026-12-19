"""Authenticated LAN gateway. Only explicitly routed methods reach the device."""

import asyncio
import hmac
import io
import json
import logging
import os
import secrets
import shutil
import ssl
import subprocess
import time
import zipfile
from collections import defaultdict, deque
from contextlib import suppress
from pathlib import Path

import aiohttp
from aiohttp import web

from . import phrases
from .archive import Archive
from .link import Link
from .pair import STATE

STATIC = Path(__file__).parent / "static"
SESSION = "__Host-bell"
TTL = 8 * 3600
SECURITY = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "default-src 'self'; img-src 'self' blob:; media-src 'self' blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
}


class Home:
    def __init__(self, state=STATE):
        self.cfg = json.loads((state / "gateway.json").read_text())
        self.password = (state / "admin.txt").read_bytes().strip()
        if len(self.password) < 16:
            raise ValueError("admin password too short")
        self.archive = Archive(state / "home.sqlite")
        self.sessions = {}
        self.attempts = defaultdict(deque)
        self.live_lock = asyncio.Lock()
        self.frame = None
        self.fetched = 0
        self.encoder = asyncio.Semaphore(1)
        self.speech_lock = asyncio.Lock()
        self.speech_cache = {}

    async def context(self, app):
        self.link = Link(self.cfg, self.archive)
        task = asyncio.create_task(self.link.watch())
        yield
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        await self.link.session.close()
        self.archive.db.close()

    def valid(self, r):
        return self.sessions.get(r.cookies.get(SESSION), 0) > time.monotonic()

    @web.middleware
    async def guard(self, r, handler):
        if r.host not in [ip + ":8443" for ip in self.cfg["host"]]:
            raise web.HTTPForbidden()
        if (r.method == "POST" or r.path == "/api/audio") and r.headers.get(
            "Origin"
        ) != "https://" + r.host:
            raise web.HTTPForbidden()
        if (
            r.path.startswith("/api/")
            and r.path not in ("/api/login", "/api/session")
            and not self.valid(r)
        ):
            raise web.HTTPUnauthorized()
        try:
            return await handler(r)
        except aiohttp.ClientResponseError as e:
            raise web.HTTPConflict() from e
        except (TimeoutError, aiohttp.ClientError) as exc:
            raise web.HTTPServiceUnavailable() from exc
        except (ValueError, KeyError, TypeError) as exc:
            raise web.HTTPBadRequest() from exc

    async def login(self, r):
        now = time.monotonic()
        for key in list(self.attempts):
            if not self.attempts[key] or self.attempts[key][-1] < now - 60:
                del self.attempts[key]
        tries = self.attempts[r.remote]
        while tries and tries[0] < now - 60:
            tries.popleft()
        if len(tries) >= 6:
            raise web.HTTPTooManyRequests()
        tries.append(now)
        data = await r.json()
        if not isinstance(data, dict) or not hmac.compare_digest(
            self.password, str(data.get("password", "")).encode()
        ):
            raise web.HTTPUnauthorized()
        tries.clear()
        token = secrets.token_urlsafe(32)
        self.sessions = {k: v for k, v in self.sessions.items() if v > now}
        self.sessions[token] = now + TTL
        resp = web.json_response(True)
        resp.set_cookie(
            SESSION,
            token,
            max_age=TTL,
            secure=True,
            httponly=True,
            samesite="Strict",
            path="/",
        )
        return resp

    async def logout(self, r):
        self.sessions.pop(r.cookies.get(SESSION), None)
        resp = web.json_response(True)
        resp.del_cookie(SESSION, secure=True, path="/")
        return resp

    async def session(self, r):
        return web.json_response(self.valid(r))

    async def reply(self, r):
        body = await r.json()
        key = body.get("id") if isinstance(body, dict) else None
        if not isinstance(key, str) or key not in phrases.MESSAGES:
            raise web.HTTPBadRequest()

        def allowed():
            return (
                self.valid(r)
                and self.link.online
                and not self.link.device.get("settings", {}).get("privacy", True)
            )

        if self.speech_lock.locked() or not allowed():
            raise web.HTTPConflict()
        async with self.speech_lock:
            if key not in self.speech_cache:
                try:
                    self.speech_cache[key] = await asyncio.to_thread(phrases.synthesize, key)
                except (ValueError, OSError, subprocess.SubprocessError) as exc:
                    raise web.HTTPServiceUnavailable() from exc
            ok = await phrases.send(self.speech_cache[key], self.link.call, allowed)
            if not ok:
                raise web.HTTPConflict()
            return web.json_response(True)

    async def state(self, r):
        items = self.archive.list(
            int(r.query.get("before", "0")),
            r.query.get("kind", ""),
            r.query.get("group", ""),
            int(r.query.get("since", "0")),
            int(r.query.get("until", "0")),
        )
        return web.json_response(
            {
                "online": self.link.online,
                "last": self.link.last,
                "device": {**self.link.device, "mp4": bool(shutil.which("ffmpeg"))},
                "events": items,
                "summary": self.archive.summary(),
                "replies": phrases.MESSAGES if os.name == "nt" else {},
            }
        )

    async def live(self, r):
        if not self.link.online:
            raise web.HTTPServiceUnavailable()
        async with self.live_lock:
            if time.monotonic() - self.fetched > 0.075:
                self.frame = await self.link.call("/live")
                self.fetched = time.monotonic()
            return web.Response(
                body=self.frame,
                content_type="image/jpeg",
                status=200 if self.frame else 204,
            )

    async def media(self, r):
        kind = r.match_info["type"]
        data = self.archive.blob(r.match_info["uid"], kind != "photo")
        if not data:
            raise web.HTTPNotFound()
        if kind == "photo":
            return web.Response(body=data, content_type="image/jpeg")
        if kind == "clip":
            return web.Response(body=data, content_type="application/zip")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if kind == "video":
                async with self.encoder:
                    return await self.video(archive)
            out = web.StreamResponse(
                headers={"Content-Type": "multipart/x-mixed-replace; boundary=bell"}
            )
            await out.prepare(r)
            start = time.monotonic()
            for file in archive.infolist()[:160]:
                if file.file_size > 1024**2:
                    break
                ts = int(file.filename.split("-")[1].split(".")[0]) / 1000
                await asyncio.sleep(min(1, max(0, start + ts - time.monotonic())))
                jpg = archive.read(file)
                await out.write(
                    b"--bell\r\nContent-Type: image/jpeg\r\nContent-Length: "
                    + str(len(jpg)).encode()
                    + b"\r\n\r\n"
                    + jpg
                    + b"\r\n"
                )
            await out.write(b"--bell--\r\n")
            return out

    async def video(self, archive):
        binary = shutil.which("ffmpeg")
        files = archive.infolist()
        if (
            not binary
            or not 1 <= len(files) <= 160
            or sum(f.file_size for f in files) > 20 * 1024**2
        ):
            raise web.HTTPNotFound()
        last_ms = int(files[-1].filename.split("-")[1].split(".")[0])
        rate = min(15, max(1, 1000 * (len(files) - 1) / max(last_ms, 1)))
        proc = await asyncio.create_subprocess_exec(
            binary,
            "-loglevel",
            "error",
            "-nostdin",
            "-f",
            "mjpeg",
            "-framerate",
            str(rate),
            "-i",
            "pipe:0",
            "-an",
            "-threads",
            "2",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "veryfast",
            "-movflags",
            "frag_keyframe+empty_moov",
            "-f",
            "mp4",
            "pipe:1",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
        )
        try:
            data = b"".join(archive.read(f) for f in files)
            video, _ = await asyncio.wait_for(proc.communicate(data), 20)
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        if proc.returncode or not video:
            raise web.HTTPServiceUnavailable()
        return web.Response(body=video, content_type="video/mp4")

    async def control(self, r):
        op = r.match_info["op"]
        data = await r.json()
        if not isinstance(data, dict):
            raise web.HTTPBadRequest()
        if op == "delete":
            async with self.link.lock:
                self.archive.erase(data["id"])
        elif op == "pin":
            self.archive.pin(data["id"])
        else:
            if not self.link.online:
                raise web.HTTPServiceUnavailable()
            result = await self.link.call("/" + op, data)
            if op == "configure":
                self.frame = None
                self.fetched = 0
            return web.json_response(json.loads(result))
        return web.json_response(True)

    async def audio(self, r):
        if not self.link.online:
            raise web.HTTPServiceUnavailable()
        timeout = aiohttp.ClientTimeout(total=305, sock_read=6, connect=5)
        async with self.link.open("/listen", timeout=timeout) as src:
            src.raise_for_status()
            ws = web.WebSocketResponse(max_msg_size=4096, heartbeat=10, compress=False)
            await ws.prepare(r)

            async def recv():
                try:
                    while self.valid(r):
                        await ws.send_bytes(await src.content.readexactly(2560))
                except (TimeoutError, OSError, asyncio.IncompleteReadError, aiohttp.ClientError):
                    pass
                finally:
                    await ws.close()

            task = asyncio.create_task(recv())
            try:
                async for msg in ws:
                    if (
                        msg.type != aiohttp.WSMsgType.BINARY
                        or len(msg.data) != 2560
                        or not self.valid(r)
                    ):
                        break
                    if not self.speech_lock.locked():
                        await self.link.call("/speak", msg.data)
            finally:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
                await ws.close()
            return ws


async def headers(r, response):
    response.headers.update(SECURITY)


async def static(r):
    return web.FileResponse(STATIC / r.match_info.get("file", "index.html"))


def create(home):
    app = web.Application(middlewares=[home.guard], client_max_size=8192)
    app.cleanup_ctx.append(home.context)
    app.on_response_prepare.append(headers)
    app.add_routes(
        [
            web.get("/", static),
            web.get("/{file:app.js|app.css|mic.js|door.svg|entry.svg}", static),
            web.post("/api/login", home.login),
            web.post("/api/logout", home.logout),
            web.get("/api/state", home.state),
            web.get("/api/session", home.session),
            web.post("/api/reply", home.reply),
            web.get("/api/live", home.live),
            web.get("/api/audio", home.audio),
            web.get("/api/{type:photo|clip|replay|video}/{uid:[a-f0-9]{32}}", home.media),
            web.post("/api/{op:ring|configure|enroll|forget|delete|pin}", home.control),
        ]
    )
    return app


if __name__ == "__main__":
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(STATE / "cert.pem", STATE / "private.pem")
    home = Home()
    web.run_app(create(home), host=home.cfg["host"], port=8443, ssl_context=ctx, access_log=None)
