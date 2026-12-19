"""Board-in-the-loop smoke test. Run against a provisioned gateway."""

import argparse
import asyncio
import io
import ssl
import zipfile

import aiohttp

from cloud.pair import STATE


async def run(host, audio):
    url = "https://" + host + ":8443"
    ctx = ssl.create_default_context(cafile=str(STATE / "cert.pem"))
    async with aiohttp.ClientSession(
        url,
        headers={"Origin": url},
        cookie_jar=aiohttp.CookieJar(unsafe=True),
        connector=aiohttp.TCPConnector(ssl=ctx),
        timeout=aiohttp.ClientTimeout(total=12),
    ) as s:
        assert (await s.get("/api/live")).status == 401

        async def get(path):
            async with s.get("/api/" + path) as resp:
                resp.raise_for_status()
                return await resp.read()

        async def status():
            async with s.get("/api/state") as resp:
                resp.raise_for_status()
                return await resp.json()

        async with s.post(
            "/api/login", json={"password": (STATE / "admin.txt").read_text().strip()}
        ) as resp:
            resp.raise_for_status()
        initial = await status()
        assert initial["online"] and not initial["device"]["settings"]["privacy"]
        previous = {e["id"] for e in initial["events"]}
        print("Board online, FPS", initial["device"]["stats"]["fps"])
        async with s.post("/api/ring", json={"silent": True}) as resp:
            assert await resp.json(), "Button debounce, retry in two seconds"
        frame = await get("live")
        assert frame.startswith(b"\xff\xd8") and frame.endswith(b"\xff\xd9")
        for _ in range(18):
            await asyncio.sleep(1)
            found = [
                e
                for e in (await status())["events"]
                if e["id"] not in previous and e["kind"] == "test" and e["ready"]
            ]
            if found:
                break
        assert found, "Event did not reach gateway"
        uid = found[0]["id"]
        assert (await get("photo/" + uid)).startswith(b"\xff\xd8")
        with zipfile.ZipFile(io.BytesIO(await get("clip/" + uid))) as z:
            assert len(z.namelist()) >= 10 and z.testzip() is None
            print("Event saved, JPEG frames", len(z.namelist()))
        if audio:
            async with s.ws_connect("/api/audio") as ws:
                for i in range(50):
                    msg = await ws.receive(timeout=4)
                    assert msg.type == aiohttp.WSMsgType.BINARY and len(msg.data) == 2560
                    await ws.send_bytes(bytes(2560))
                    if i % 4 == 0:
                        assert (await get("live")).startswith(b"\xff\xd8")
            print("Audio packets received and silence sent", i + 1)
        assert (await status())["online"]
        assert (await s.post("/api/logout")).status == 200
        assert (await s.get("/api/state")).status == 401
        print("PASS")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--audio", action="store_true", help="briefly read microphone PCM, no recording")
    opts = p.parse_args()
    asyncio.run(run(opts.host, opts.audio))
