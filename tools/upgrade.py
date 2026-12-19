"""USB service update for paired AIMaix boards. No eMMC rewrite, no network shell."""

import argparse
import asyncio
import hashlib
import io
import json
import re
import secrets
import tarfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import aiohttp

from cloud.link import Link
from cloud.pair import STATE

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.2.0"


def bundle():
    model = ROOT / "firmware/models/parcel.kmodel"
    if (
        hashlib.sha256(model.read_bytes()).hexdigest()
        != (model.with_suffix(".sha256")).read_text().split()[0]
    ):
        raise ValueError("model checksum")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for f in [
            *sorted((ROOT / "edge").glob("*.py")),
            ROOT / "firmware/board_test.py",
            ROOT / "firmware/KENDRYTE-LICENSE",
            model,
        ]:
            tf.add(
                f, arcname=("edge/" if f.parent.name == "edge" else "") + f.name, recursive=False
            )
    return buf.getvalue()


def command(port, cmd, timeout=12):
    token = secrets.token_hex(6)
    port.reset_input_buffer()
    port.write(("\r( " + cmd + " ); echo " + token + "=$?\r").encode("ascii"))
    end = time.monotonic() + timeout
    output = b""
    while time.monotonic() < end:
        output += port.read(4096)
        match = re.search(rb"\n" + token.encode() + rb"=(\d+)\r", output)
        if match:
            if match[1] != b"0":
                raise RuntimeError("serial step failed: " + output.decode(errors="replace")[-300:])
            return
    raise TimeoutError("COM not at a Linux prompt or command timed out")


def transfer(port, data, dest):
    key = "/" + secrets.token_hex(12)
    sha = hashlib.sha256(data).hexdigest()

    class File(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.client_address[0] != "192.168.230.1" or self.path != key:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    with HTTPServer(("192.168.230.2", 0), File) as srv:
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://192.168.230.2:{srv.server_port}{key}"
            command(
                port, f"wget -q -T 20 -O {dest} {url} && echo '{sha}  {dest}' | sha256sum -c -", 40
            )
        finally:
            srv.shutdown()


async def update(port, data):
    cfg = json.loads((STATE / "gateway.json").read_text())
    link = Link(cfg, None)

    async def state():
        return json.loads(await link.call("/state"))["device"]

    try:
        if cfg["endpoint"] != "https://192.168.230.1:18785":
            raise ValueError("use the paired USB link")
        before = await state()
        if before["version"] not in ("0.1.0", VERSION):
            raise ValueError("unsupported version")
        command(
            port,
            "test -f /opt/doorbell/edge/core.py && test -f /etc/doorbell/config.json && test -x /etc/init.d/S95doorbell && test ! -d /opt/doorbell.next",
        )
        pin = cfg["fingerprint"]
        if not re.fullmatch("[0-9a-f]{64}", pin):
            raise ValueError("invalid pairing")
        command(
            port,
            'python3 -c \'import hashlib,ssl; der=ssl.PEM_cert_to_DER_cert(open("/etc/doorbell/cert.pem").read()); assert hashlib.sha256(der).hexdigest()=="'
            + pin
            + "\"'",
        )
        transfer(port, data, "/tmp/bell-release.tgz")
        command(
            port,
            "mkdir /opt/doorbell.next && gzip -dc /tmp/bell-release.tgz | tar xf - -C /opt/doorbell.next && cd /opt/doorbell.next && python3 -B -c 'from edge.core import Device; from edge.parcel import ParcelDetector' && sync",
        )
        backup = "/opt/doorbell.prev-" + secrets.token_hex(4)
        print("Previous version retained at", backup, flush=True)
        service = "/etc/init.d/S95doorbell"
        command(
            port,
            f"{service} stop && mv /opt/doorbell {backup} && mv /opt/doorbell.next /opt/doorbell && sync && {service} start",
            25,
        )
        try:
            for _ in range(15):
                await asyncio.sleep(1)
                try:
                    status = await state()
                except (OSError, aiohttp.ClientError, ValueError):
                    continue
                if status["version"] != VERSION or status["button"] == "fault":
                    continue
                if status["settings"]["privacy"] or (
                    status["camera"] and status["stats"].get("model") in ("custom", "parcel-v1")
                ):
                    print("Healthy", VERSION, status["stats"].get("model", "privacy"))
                    return
            raise RuntimeError("device did not pass startup checks")
        except BaseException:
            command(
                port,
                f"{service} stop && mv /opt/doorbell {backup}.failed && mv {backup} /opt/doorbell && {service} start",
                20,
            )
            raise
    finally:
        await link.session.close()


if __name__ == "__main__":
    import serial

    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True)
    args = ap.parse_args()
    image = bundle()
    with serial.Serial(args.port, 115200, timeout=0.15) as port:
        asyncio.run(update(port, image))
