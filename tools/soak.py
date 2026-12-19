"""Short concurrent preview check on a paired gateway. Never saves images."""

import argparse
import asyncio
import ssl
import statistics
import time

import aiohttp

from cloud.pair import STATE


async def run(host, duration):
    base = "https://" + host + ":8443"
    ctx = ssl.create_default_context(cafile=str(STATE / "cert.pem"))
    frames = [0, 0]
    failures = 0
    samples = []
    async with aiohttp.ClientSession(
        base,
        headers={"Origin": base},
        cookie_jar=aiohttp.CookieJar(unsafe=True),
        connector=aiohttp.TCPConnector(ssl=ctx),
        timeout=aiohttp.ClientTimeout(total=8),
    ) as s:
        async with s.post(
            "/api/login", json={"password": (STATE / "admin.txt").read_text().strip()}
        ) as login:
            login.raise_for_status()
        start = time.monotonic()

        async def poll(i):
            nonlocal failures
            while time.monotonic() - start < duration:
                try:
                    async with s.get("/api/live") as resp:
                        img = await resp.read()
                        if (
                            resp.status == 200
                            and img.startswith(b"\xff\xd8")
                            and img.endswith(b"\xff\xd9")
                        ):
                            frames[i] += 1
                        else:
                            failures += 1
                except (aiohttp.ClientError, TimeoutError):
                    failures += 1
                await asyncio.sleep(0.16 if i else 0.1)

        async def monitor():
            while time.monotonic() - start < duration:
                async with s.get("/api/state") as resp:
                    resp.raise_for_status()
                    state = await resp.json()
                    dev = state["device"]
                    if not state["online"] or dev["settings"]["privacy"]:
                        raise RuntimeError("doorbell offline or privacy enabled")
                    if (
                        dev["stats"].get("model") != "parcel-v1"
                        or dev["stats"].get("parcel_ms") is None
                    ):
                        raise RuntimeError("enable parcel monitoring and arm device")
                    samples.append((dev["stats"]["fps"], dev["stats"]["parcel_ms"]))
                await asyncio.sleep(1)

        try:
            async with asyncio.TaskGroup() as jobs:
                jobs.create_task(poll(0))
                jobs.create_task(poll(1))
                jobs.create_task(monitor())
        finally:
            async with s.post("/api/logout", json={}) as logout:
                logout.raise_for_status()
        print(
            "clients",
            frames,
            "failures",
            failures,
            "status samples",
            len(samples),
            "min fps",
            min(a for a, _ in samples),
            "median parcel ms",
            statistics.median(b for _, b in samples),
        )
        if failures or min(frames) == 0:
            raise RuntimeError("preview check failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--seconds", type=int, default=300)
    opts = parser.parse_args()
    if opts.seconds < 1:
        parser.error("positive seconds required")
    asyncio.run(run(opts.host, opts.seconds))
